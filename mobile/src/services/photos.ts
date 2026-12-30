export interface Photo {
  placeId: number;
  source: string;
  image: string;
  author: string;
  license: string;
  reviewedAt: string;
  reviewer: string;
}

// Only publish reviewed Commons thumbnails, never a category or an OSM tag alone.
export const approved: Record<number, Photo> = {
  47: {
    placeId: 47,
    source: 'https://commons.wikimedia.org/wiki/File:Jardin_Majorelle_(15560637219).jpg',
    image: 'https://upload.wikimedia.org/wikipedia/commons/thumb/7/75/Jardin_Majorelle_(15560637219).jpg/500px-Jardin_Majorelle_(15560637219).jpg',
    author: 'Carlos ZGZ', license: 'CC0 1.0', reviewedAt: '2026-12-25', reviewer: 'SmartTourism documentation',
  },
};

export function verified(id: number, photo?: Photo) {
  if (!photo || photo.placeId !== id || !photo.author.trim() || !photo.reviewer.trim() ||
      !['CC BY-SA 4.0','CC BY 4.0','CC0 1.0'].includes(photo.license) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(photo.reviewedAt) ||
      !Number.isFinite(Date.parse(photo.reviewedAt)) ||
      new Date(photo.reviewedAt).toISOString().slice(0, 10) !== photo.reviewedAt || Date.parse(photo.reviewedAt) > Date.now()) return false;
  try {
    const source = new URL(photo.source);
    const image = new URL(photo.image);
    if (source.username || source.password || image.username || image.password ||
        source.search || image.search || source.hash || image.hash) return false;
    return source.origin === 'https://commons.wikimedia.org' && source.pathname.startsWith('/wiki/File:') &&
      image.origin === 'https://upload.wikimedia.org' && image.pathname.startsWith('/wikipedia/commons/thumb/') &&
      decodeURIComponent(image.pathname.split('/').at(-2) ?? '') === decodeURIComponent(source.pathname.slice(11)) &&
      source.pathname.length > 11;
  } catch {
    return false;
  }
}
