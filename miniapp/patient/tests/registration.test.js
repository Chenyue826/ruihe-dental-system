const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const app=JSON.parse(fs.readFileSync(path.join(root,'app.json')));
for(const page of app.pages){
 for(const ext of ['.js','.json','.wxml'])assert.ok(fs.existsSync(path.join(root,page+ext)),page+ext+' required for native page registration');
 const config=JSON.parse(fs.readFileSync(path.join(root,page+'.json')));assert.notEqual(config.component,true,'Page cannot be registered as component');
 const wxml=fs.readFileSync(path.join(root,page+'.wxml'),'utf8');
 for(const m of wxml.matchAll(/wx:(?:if|elif)="([^"]+)"/g))assert.ok(m[1].startsWith('{{')&&m[1].endsWith('}}'),page+' has a literal conditional instead of a bound expression: '+m[1]);
}
console.log('PASS: all '+app.pages.length+' pages have native JS/JSON/WXML configuration');
