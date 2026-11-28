const assert = require('node:assert/strict');
const { validPoint, distanceKm, listStores } = require('../utils/geo');
const a = { latitude: 23, longitude: 113 };
assert.equal(validPoint({ latitude: null, longitude: null }), false);
assert.equal(validPoint({ latitude: '23', longitude: 113 }), false);
assert.equal(validPoint({ latitude: 91, longitude: 113 }), false);
assert.equal(validPoint({ latitude: 23, longitude: NaN }), false);
assert.equal(distanceKm(a, a), 0);
assert.equal(distanceKm(a, null), null);
assert.ok(Math.abs(distanceKm({latitude:0, longitude:0}, {latitude:0, longitude:1}) - 111.195) < 0.01);
const rows = [
  {id:1, name:'门店一', address:'北街', latitude:23.1, longitude:113},
  {id:2, name:'门店二', address:'南街', latitude:23.01, longitude:113},
  {id:3, name:'未配置', address:'', latitude:null, longitude:null}
];
assert.deepEqual(listStores(rows, a, '').map(s=>s.id), [2,1,3]);
assert.deepEqual(listStores(rows, null, '').map(s=>s.id), [1,2,3]);
assert.deepEqual(listStores(rows, a, ' 南街 ').map(s=>s.id), [2]);
assert.equal(listStores(rows, null, '')[0].distanceLabel, '');
assert.equal(listStores(rows, a, '')[2].canNavigate, false);
assert.equal(rows[0].distanceKm, undefined);
assert.equal(listStores(rows, a, '不存在').length, 0);
console.log('PASS: coordinate validation, known distance, sorting, denied-location fallback, search, unconfigured store and source immutability');
