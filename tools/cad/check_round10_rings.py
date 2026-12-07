import bpy, bmesh, json, math, os, sys
bpy.ops.wm.open_mainfile(filepath=r'C:\Users\Firstly\eit-library\Library-of-EIT\assets\models\eit-library\cad-v1\floor-5f.blend')
errors=[]
report={}
for sid, columns, radius in (('5F-C101',10,2.374),('5F-C102',8,1.900)):
    parts=sorted([o for o in bpy.data.objects if o.get('kind')=='shelf_part' and o.get('shelf_id')==sid],key=lambda o:int(o['bay_index']))
    if len(parts)!=columns: errors.append(f'{sid}: {len(parts)} columns')
    rows=[]
    for part in parts:
        mesh=part.data
        parent=list(range(len(mesh.vertices)))
        def find(x):
            while parent[x]!=x:
                parent[x]=parent[parent[x]]; x=parent[x]
            return x
        def union(a,b):
            ra,rb=find(a),find(b)
            if ra!=rb: parent[rb]=ra
        groups={}
        for poly in mesh.polygons:
            mat=mesh.materials[poly.material_index]
            if not mat or not mat.name.startswith('Book_'): continue
            ids=list(poly.vertices)
            for v in ids[1:]: union(ids[0],v)
            groups.setdefault(find(ids[0]),set()).update(ids)
        a0,a1=float(part['arc_start_plan_deg']),float(part['arc_end_plan_deg'])
        bad=0; tiers=[0,0,0]; radial_means=[]
        for ids in groups.values():
            pts=[mesh.vertices[i].co for i in ids]
            if len(ids) not in (4,8): bad+=1; continue
            angles=[math.degrees(math.atan2(-p.y,p.x)) for p in pts]
            for angle in angles:
                d0=(angle-a0+180)%360-180; d1=(angle-a1+180)%360-180
                if d0 < -0.02 or d1 > 0.02: bad+=1; break
            z=sum(p.z for p in pts)/len(pts)
            tier=min(range(3),key=lambda i:abs(z-(0.12+i*0.28+0.10)))
            tiers[tier]+=1
            radial_means.append(sum(math.hypot(p.x,p.y) for p in pts)/len(pts))
        zs=[(part.matrix_world @ v.co).z for v in mesh.vertices]
        rows.append({'name':part.name,'arc_m':round(float(part['arc_length_m']),6),'bad':bad,'tiers':tiers,'book_groups':len(groups),'zmin':round(min(zs),4),'zmax':round(max(zs),4),'book_radius_mean':round(sum(radial_means)/len(radial_means),4) if radial_means else 0})
        if bad: errors.append(f'{part.name}: {bad} book groups out of bounds/incomplete')
        if min(tiers)==0: errors.append(f'{part.name}: empty tier')
        if abs(min(zs)-18.0)>0.002 or abs(max(zs)-19.05)>0.002: errors.append(f'{part.name}: height {min(zs)}..{max(zs)}')
        if radial_means and min(radial_means) < radius-0.40: errors.append(f'{part.name}: books not on outward face')
    arcs=[r['arc_m'] for r in rows]
    report[sid]={'columns':len(parts),'radius_m':radius,'arc_min_m':min(arcs),'arc_max_m':max(arcs),'arc_spread_mm':(max(arcs)-min(arcs))*1000,'parts':rows}
    if max(arcs)-min(arcs)>0.0005: errors.append(f'{sid}: unequal arcs {arcs}')
report['arc_between_rings_mm']=abs(report['5F-C101']['arc_min_m']-report['5F-C102']['arc_min_m'])*1000
report['errors']=errors
report['ok']=not errors
with open(r'C:\Users\Firstly\eit-library\Library-of-EIT\cad\plans\floor-5f-round10-check.json','w',encoding='utf-8',newline='\n') as fh: json.dump(report,fh,ensure_ascii=False,indent=1)
print('ROUND10 CHECK','PASS' if not errors else 'FAIL')
print(' arcs', {k:(v['arc_min_m'],v['arc_max_m'],v['arc_spread_mm']) for k,v in report.items() if k.startswith('5F-')})
print(' between', report['arc_between_rings_mm'],'mm')
for e in errors: print(' -',e)
