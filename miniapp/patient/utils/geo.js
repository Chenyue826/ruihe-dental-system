function validPoint(p) {
  return !!p && typeof p.latitude === 'number' && Number.isFinite(p.latitude) && Math.abs(p.latitude) <= 90 &&
    typeof p.longitude === 'number' && Number.isFinite(p.longitude) && Math.abs(p.longitude) <= 180;
}
function distanceKm(a, b) {
  if (!validPoint(a) || !validPoint(b)) return null;
  const r = Math.PI / 180;
  const x = Math.sin((b.latitude - a.latitude) * r / 2) ** 2 +
    Math.cos(a.latitude * r) * Math.cos(b.latitude * r) * Math.sin((b.longitude - a.longitude) * r / 2) ** 2;
  return 6371.0088 * 2 * Math.asin(Math.sqrt(Math.min(1, Math.max(0, x))));
}
function listStores(stores, location, query) {
  const term = (query || '').trim().toLowerCase();
  return stores.filter(s => !term || (s.name + ' ' + s.address).toLowerCase().includes(term)).map(s => {
    const km = distanceKm(location, s);
    return Object.assign({}, s, {
      canNavigate: validPoint(s), distanceKm: km,
      distanceLabel: km === null ? '' : (km < 1 ? Math.round(km * 1000) + '米' : km.toFixed(1) + '公里')
    });
  }).sort((a, b) => (a.distanceKm === null ? Infinity : a.distanceKm) - (b.distanceKm === null ? Infinity : b.distanceKm) || a.id - b.id);
}
module.exports = { validPoint, distanceKm, listStores };
