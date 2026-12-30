import { mapPoint } from './catalogue.ts';
import type { MapSize, Point, Region } from './geo.ts';

type LocatedPlace = { place_id: number; latitude: number | null; longitude: number | null };
type Pin<T> = { kind: 'pin'; key: string; point: Point; place: T };
type Cluster<T> = { kind: 'cluster'; key: string; point: Point; places: T[] };

export function groupMarkers<T extends LocatedPlace>(places: T[], region: Region, size: MapSize, selectedId?: number) {
  const markers: (Pin<T> | Cluster<T>)[] = [];
  const groups: { seed: Point; points: Point[]; places: [T, ...T[]] }[] = [];
  const xScale = size.width / region.longitudeDelta;
  const yScale = size.height / region.latitudeDelta;
  // The API caps the input at 60. A short scan avoids grid-boundary splits and extra dependencies.
  for (const place of [...places].sort((a, b) => a.place_id - b.place_id)) {
    const point = mapPoint(place.latitude, place.longitude);
    if (!point) continue;
    if (place.place_id === selectedId || size.width <= 0 || size.height <= 0) {
      markers.push({ kind: 'pin', key: String(place.place_id), point, place });
      continue;
    }
    const group = groups.find(({ seed }) => Math.hypot(
      (point.longitude - seed.longitude) * xScale, (point.latitude - seed.latitude) * yScale,
    ) <= 36);
    if (group) {
      group.points.push(point);
      group.places.push(place);
    } else {
      groups.push({ seed: point, points: [point], places: [place] });
    }
  }
  for (const { seed, points, places: members } of groups) {
    if (members.length === 1) {
      markers.push({ kind: 'pin', key: String(members[0].place_id), point: seed, place: members[0] });
    } else {
      const point = {
        latitude: points.reduce((sum, member) => sum + member.latitude, 0) / members.length,
        longitude: points.reduce((sum, member) => sum + member.longitude, 0) / members.length,
      };
      markers.push({ kind: 'cluster', key: 'group-' + members.map(member => member.place_id).join('-'),
        point, places: members });
    }
  }
  return markers;
}
