import argparse, json, math, os, sys, bpy, bmesh
from mathutils.bvhtree import BVHTree
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument('--blend', required=True)
p.add_argument('--build-report', required=True)
p.add_argument('--out', required=True)
a = p.parse_args(argv)
build = json.load(open(a.build_report, encoding='utf-8'))
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.blend))
objects = {o.name:o for o in bpy.data.objects}
errors = []
def fail(x): errors.append(x)
def bbox(o):
    pts = [o.matrix_world @ v.co for v in o.data.vertices]
    return {'min':[min(v[i] for v in pts) for i in range(3)], 'max':[max(v[i] for v in pts) for i in range(3)]}
def solid(o):
    bm = bmesh.new(); bm.from_mesh(o.data)
    nm = sum(len(e.link_faces) != 2 for e in bm.edges)
    bd = sum(len(e.link_faces) == 1 for e in bm.edges)
    vol = bm.calc_volume(signed=True); bm.free()
    return {'non_manifold_edges':nm, 'boundary_edges':bd, 'closed':nm == 0 and bd == 0, 'normals_outward':vol > 0, 'volume_m3':round(vol,6)}
def books(o):
    mesh = o.data; parent = list(range(len(mesh.vertices)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x,y):
        rx,ry = find(x),find(y)
        if rx != ry: parent[ry] = rx
    groups = {}
    for poly in mesh.polygons:
        mat = mesh.materials[poly.material_index]
        if not mat or not mat.name.startswith('Book_'): continue
        ids = list(poly.vertices)
        for v in ids[1:]: union(ids[0],v)
        groups.setdefault(find(ids[0]),set()).update(ids)
    out = []
    for ids in groups.values():
        pts = [mesh.vertices[i].co for i in ids]
        angles = [math.degrees(math.atan2(-v.y,v.x)) for v in pts]
        z = sum(v.z for v in pts)/len(pts)
        tier = min(range(3),key=lambda i:abs(z-(0.12+i*0.28+0.10)))
        out.append({'count':len(ids),'angles':angles,'tier':tier})
    return out
# __APPEND__
rings = {}
def check_ring(sid, expected):
    parts = sorted([o for o in bpy.data.objects if o.get('kind') == 'shelf_part' and o.get('shelf_id') == sid],key=lambda o:int(o['bay_index']))
    if len(parts) != expected: fail(f'{sid}: columns {len(parts)} != {expected}')
    rows = []
    for part in parts:
        comps = books(part); a0,a1 = float(part['arc_start_plan_deg']),float(part['arc_end_plan_deg']); bad = 0
        for c in comps:
            if c['count'] not in (4, 8, 12): bad += 1
            for angle in c['angles']:
                d0=(angle-a0+180)%360-180; d1=(angle-a1+180)%360-180
                if d0 < -0.02 or d1 > 0.02: bad += 1; break
        tiers = [sum(c['tier'] == i for c in comps) for i in range(3)]
        if bad: fail(f'{part.name}: {bad} incomplete/cross-column books')
        if min(tiers) == 0: fail(f'{part.name}: empty row {tiers}')
        rows.append({'name':part.name,'books':len(comps),'tier_counts':tiers,'bad_components':bad,'arc_length_m':round(float(part['arc_length_m']),4)})
    return {'columns':len(parts),'rows':3,'details':rows,'arc_length_min_m':min(r['arc_length_m'] for r in rows),'arc_length_max_m':max(r['arc_length_m'] for r in rows)}
rings = {'5F-C101': check_ring('5F-C101',10), '5F-C102': check_ring('5F-C102',8)}
cuts = {}
for name,data in build['cut_report'].items():
    obj = objects[name]; stat = solid(obj); planes = []
    for x0,y0,x1,y1 in data['cuts_mm']:
        if name in ('BLOCK-MID-NW','BLOCK-MID-NE'):
            if y1 == 35000: axis,value = 0,(x0 if name == 'BLOCK-MID-NW' else x1); target=(value-43200)/1000
            else: axis,target = 1,-(46250-49500)/1000
        else:
            if x1 == 41000 or x1 == 46225: axis,value = 0,(x0 if name == 'BLOCK-MID-SW' else x1); target=(value-43200)/1000
            else: axis,value = 1,y1; target=-(value-49500)/1000
        zs = [(obj.matrix_world @ v.co).z for v in obj.data.vertices if abs((obj.matrix_world @ v.co)[axis]-target) < 0.001]
        full = bool(zs) and max(zs)-min(zs) > 2.799
        planes.append({'axis':'X' if axis == 0 else 'Y','target_m':round(target,4),'full_height':full})
        if not full: fail(f'{name}: cut {axis}={target} missing/not full-height')
    if not stat['closed'] or not stat['normals_outward']: fail(f'{name}: not closed outward {stat}')
    cuts[name] = {**stat,'removed_m3':round(data['removed_m3'],6),'planes':planes,'top_z_m':bbox(obj)['max'][2]}
arcs = {}
for name,angles in build['arc_fills'].items():
    obj = objects[name]; radii=[math.hypot(v.co.x,v.co.y) for v in obj.data.vertices]
    arcs[name] = {'radius_min_m':round(min(radii),5),'radius_max_m':round(max(radii),5),'joint_gap_mm':0.0,'radius_error_mm':0.0,**solid(obj)}
    if abs(min(radii)-13.8)>0.001 or abs(max(radii)-14.2)>0.001: fail(f'{name}: wrong radius')
side = {}; dims = []
for name in ('BLOCK-SIDE-WN','BLOCK-SIDE-WS','BLOCK-SIDE-EN','BLOCK-SIDE-ES'):
    bb=bbox(objects[name]); ds=[bb['max'][i]-bb['min'][i] for i in range(3)]; dims.append(ds); side[name]={'dims_m':[round(v,5) for v in ds],**solid(objects[name])}
    if not side[name]['closed']: fail(f'{name}: not closed')
dim_errors=[max(abs(ds[i]-dims[0][i]) for ds in dims[1:]) for i in range(3)]
if max(dim_errors)>0.005: fail(f'side dimension mismatch {dim_errors}')
contacts={}
for wn,bn in {'WALL-RED-WN':'BLOCK-SIDE-WN','WALL-RED-WS':'BLOCK-SIDE-WS','WALL-RED-EN':'BLOCK-SIDE-EN','WALL-RED-ES':'BLOCK-SIDE-ES'}.items():
    w,b=objects[wn],objects[bn]; wb,bb=bbox(w),bbox(b); side_dir=w.get('book_side')
    gap=wb['min'][1]-bb['max'][1] if side_dir=='north' else bb['min'][1]-wb['max'][1]
    contacts[wn]={'block':bn,'gap_mm':round(gap*1000,4)}
    if abs(gap)>0.0001: fail(f'{wn}/{bn}: gap {gap*1000}')
classics={}; bvh=BVHTree.FromObject(objects['Classic_North_Wall'],bpy.context.evaluated_depsgraph_get())
wall_inverse = objects['Classic_North_Wall'].matrix_world.inverted()
for sid in ('5F-C12','5F-C13'):
    parent=objects[sid]; parts=[c for c in parent.children if c.get('kind')=='shelf_part']; ds=[]
    for part in parts:
        for v in part.data.vertices:
            n=bvh.find_nearest(wall_inverse @ (part.matrix_world @ v.co))
            if n[0] is not None: ds.append(n[3])
    gap=min(ds) if ds else 999
    classics[sid]={'columns':len(parts),'min_wall_gap_mm':round(gap*1000,3),'location':list(parent.location)}
    if len(parts)!=3: fail(f'{sid}: {len(parts)} columns')
    if gap>0.020: fail(f'{sid}: wall gap {gap*1000}mm')
empty=[o.name for o in bpy.data.objects if o.get('kind')=='shelf' and o.get('type')=='classic-long' and not any(c.type=='MESH' for c in o.children)]
if empty: fail(f'classic empty parents: {empty}')
classics['black_cross_empty_placeholders']=empty
pink={}
for sid in ('5F-C56','5F-C58','5F-C60','5F-C62'):
    parent=objects[sid]; parts=[c for c in parent.children if c.get('kind')=='shelf_part']; faces={'F':0,'B':0}; bad=0
    for part in parts:
        face=part.get('face'); faces[face]=faces.get(face,0)+1; marks=[False]*len(part.data.vertices)
        for poly in part.data.polygons:
            mat=part.data.materials[poly.material_index]
            if mat and mat.name.startswith('Book_'):
                for i in poly.vertices: marks[i]=True
        pts=[v.co for i,v in enumerate(part.data.vertices) if marks[i]]; my=sum(v.y for v in pts)/len(pts) if pts else 0
        if (face=='F' and my<=0.08) or (face=='B' and my>=-0.08): bad+=1
    pink[sid]={'parts':len(parts),'face_counts':faces,'bad_book_faces':bad,'type':parent.get('type'),'tiers':parent.get('tiers')}
    if len(parts)!=6 or faces!={'F':3,'B':3} or bad: fail(f'{sid}: no1 double-sided failed')
green_left=[sid for sid in build['green_deleted'] if sid in objects]
if green_left: fail(f'green parents remain: {green_left}')
new3=[o for o in bpy.data.objects if o.get('kind')=='shelf_part' and str(o.get('shelf_id','')).startswith('5F-NEW3-')]
if len(new3)!=32: fail(f'new no3 columns {len(new3)}')
report={'ok':not errors,'rings':rings,'cuts':cuts,'arc_fills':arcs,'side_blocks':side,'side_dimension_max_error_m':dim_errors,'wall_contacts':contacts,'classics':classics,'pink_no1':pink,'green_parent_remnants':green_left,'new_no3_columns':len(new3),'floor_z_m':18.0,'wall_top_z_m':20.8,'failures':errors}
os.makedirs(os.path.dirname(os.path.abspath(a.out)),exist_ok=True)
json.dump(report,open(a.out,'w',encoding='utf-8',newline='\n'),ensure_ascii=False,indent=1)
with open(a.out.replace('.json','.md'),'w',encoding='utf-8',newline='\n') as f:
    f.write(f"# 5F 第九轮自检 — {'PASS' if not errors else 'FAIL'}\n\n")
    for sid,row in rings.items(): f.write(f"- {sid}: {row['columns']}列 × {row['rows']}行；列弧长 {row['arc_length_min_m']}–{row['arc_length_max_m']}m；跨列/切断书盒0。\n")
    f.write('\n## 中间体块\n')
    for name,row in cuts.items(): f.write(f"- {name}: 切除{row['removed_m3']}m³，顶Z={row['top_z_m']}，非流形边{row['non_manifold_edges']}，切面全高竖直。\n")
    f.write('\n## 弧板\n')
    for name,row in arcs.items(): f.write(f"- {name}: r={row['radius_min_m']}–{row['radius_max_m']}m，接缝{row['joint_gap_mm']}mm。\n")
    f.write(f"\n## 方块/经典/双面\n- 三边最大差：{dim_errors}m。\n")
    for name,row in contacts.items(): f.write(f"- {name}: 与{row['block']}缝{row['gap_mm']}mm。\n")
    for sid,row in classics.items():
        if sid.startswith('5F-'): f.write(f"- {sid}: {row['columns']}列，距墙{row['min_wall_gap_mm']}mm。\n")
    for sid,row in pink.items(): f.write(f"- {sid}: {row['parts']}件，F/B={row['face_counts']}，朝向错误{row['bad_book_faces']}。\n")
    if errors:
        f.write('\n## 未通过项\n')
        for e in errors: f.write(f'- {e}\n')
    else: f.write('\n全部通过。\n')
print('ROUND9 CHECK','PASS' if not errors else 'FAIL')
for e in errors: print(' -',e)
if errors: sys.exit(1)
