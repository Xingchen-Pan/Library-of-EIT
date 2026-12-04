import type { Floor } from "../spatial/floors";
import { sampleFloorSize, shelvesOn } from "../spatial/floors";
import { useGuide } from "../stores/guide";

export function FloorPlan({ floor }: { floor: Floor }) {
  const { shelfId, selectShelf } = useGuide();
  const { width, depth } = sampleFloorSize;
  return (
    <div className="plan-board">
      <div className="plan-compass" title="上方为北">
        ↑ N
      </div>
      <section
        className="plan-room"
        aria-label={`${floor} 平面图`}
        style={{ aspectRatio: `${width} / ${depth}` }}
      >
        {shelvesOn(floor).map((shelf) => (
          <button
            type="button"
            key={shelf.id}
            className="shelf"
            aria-pressed={shelfId === shelf.id}
            style={{
              left: `${((shelf.x + width / 2) / width) * 100}%`,
              top: `${((shelf.z + depth / 2) / depth) * 100}%`,
            }}
            onClick={() => selectShelf(shelf.id)}
          >
            <strong>{shelf.id}</strong>
            <span>{shelf.section}</span>
          </button>
        ))}
        <span className="entrance">↑ 入口</span>
      </section>
    </div>
  );
}
