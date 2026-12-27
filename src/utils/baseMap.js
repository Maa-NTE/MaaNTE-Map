import L from 'leaflet'
import { MAX_ZOOM, MIN_ZOOM } from '../constants/mapApp'
import { MAP_HEIGHT, MAP_TILE_URL, MAP_WIDTH, TILE_SIZE, gameToMapLatLng } from '../data/locations'
import photo from '../data/orthophoto.json'
import { publicAssetUrl } from './assets'

export const hasOrthophoto = import.meta.env.MAANTE_HAS_ORTHO
const standardBounds = L.latLngBounds([-MAP_HEIGHT, 0], [0, MAP_WIDTH])
const photoBounds = L.latLngBounds(gameToMapLatLng(photo.origin), gameToMapLatLng({
  x: photo.origin.x + photo.width * photo.cmPerPixel,
  y: photo.origin.y + photo.height * photo.cmPerPixel,
}))

export function baseMapBounds(orthophoto) {
  return orthophoto ? photoBounds : standardBounds
}

// Both maps keep the same CRS and overlay coordinates. Only the imagery changes.
export function setBaseMap(map, previous, orthophoto, options = {}) {
  previous?.remove()
  const bounds = baseMapBounds(orthophoto)
  const url = orthophoto ? '/ortho/{z}/{x}/{y}.{ext}' : MAP_TILE_URL
  const layer = L.tileLayer(publicAssetUrl(url), {
    bounds,
    minZoom: MIN_ZOOM,
    maxZoom: MAX_ZOOM,
    minNativeZoom: orthophoto ? photo.minZoom : -6,
    maxNativeZoom: orthophoto ? photo.maxNativeZoom : 0,
    ext: ({ z }) => z === photo.maxNativeZoom ? 'avif' : 'webp',
    className: orthophoto ? 'orthophoto' : 'standard-map',
    noWrap: true,
    tileSize: TILE_SIZE,
    keepBuffer: 2,
    updateWhenZooming: false,
    ...options,
  })
  // The standard JPEG pyramid has opaque padding on its east and south edges.
  if (!orthophoto) layer.on('tileloadstart', ({ coords, tile }) => {
    const scale = map.options.crs.scale(coords.z)
    const right = Math.max(0, (coords.x + 1) * TILE_SIZE - MAP_WIDTH * scale)
    const bottom = Math.max(0, (coords.y + 1) * TILE_SIZE - MAP_HEIGHT * scale)
    if (right || bottom) tile.style.clipPath = `inset(0 ${right / TILE_SIZE * 100}% ${bottom / TILE_SIZE * 100}% 0)`
  })
  return layer.addTo(map)
}
