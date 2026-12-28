const {geocoding}=require('/home/claude/pol/geo/sgg/x/package/dist/index.js'); const fs=require('fs'); const P=JSON.parse(fs.readFileSync(process.argv[2])); let bad=0;
for(const [a,b,la,lo] of P){ let r=null; try{ r=geocoding.geocode(lo,la) }catch(e){}; const n=r&&r.sigungu?r.sigungu.sig_kor_nm:'(밖)'; const s=r&&r.sigungu?r.sigungu.sido_nm||'':''; const ok=n.replace(/\s/g,'').startsWith(b)||n===b||n.split(' ')[0]===b; if(!ok){bad++; console.log(a,b,la,lo,'→',s,n)} }
console.log('곳',P.length,'어긋남',bad);
