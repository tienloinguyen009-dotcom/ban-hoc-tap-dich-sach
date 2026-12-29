const $=i=>document.getElementById(i);
const el=(tag,props={},...kids)=>{const e=Object.assign(document.createElement(tag),props);e.append(...kids);return e};
const say=(id,t,c)=>{$(id).textContent=t;$(id).className="st "+(c||"")};
const store={get:k=>{try{return localStorage.getItem(k)}catch(e){return null}},set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
const LANGS={vi:"Tiếng Việt",en:"Tiếng Anh",fr:"Tiếng Pháp",de:"Tiếng Đức",it:"Tiếng Ý",es:"Tiếng Tây Ban Nha",ja:"Tiếng Nhật",zh:"Tiếng Trung",ko:"Tiếng Hàn",ru:"Tiếng Nga"};
const STATUS={ready:"Sẵn sàng",running:"⏳ Đang dịch",paused:"⏸ Tạm dừng",done:"✅ Xong",error:"⚠ Lỗi"};
async function api(url,opt){const r=await fetch(url,opt);if(!r.ok){const d=await r.json().catch(()=>({}));throw Error(typeof d.detail=="string"?d.detail:"Lỗi "+r.status)}return r}
const json=async(u,o)=>(await api(u,o)).json();
const form=o=>{const f=new FormData();for(const k in o)f.append(k,o[k]);return f};
const send=(m,u,b)=>json(u,{method:m,headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});

for(const id of["src","tgt"])for(const k in LANGS)$(id).append(el("option",{value:k,textContent:LANGS[k]}));
$("src").value="en";$("tgt").value="vi";
$("style").value=store.get("bht_style")||"catholic";$("style").onchange=()=>store.set("bht_style",$("style").value);
function theme(t){document.documentElement.dataset.theme=t;store.set("bht_theme",t);document.querySelectorAll("#tg button").forEach(b=>b.classList.toggle("on",b.dataset.t==t))}
document.querySelectorAll("#tg button").forEach(b=>b.onclick=()=>theme(b.dataset.t));theme(document.documentElement.dataset.theme);
/* ô gõ tay lưu trong localStorage; file lớn lưu trong IndexedDB (localStorage quá nhỏ) */
let gfiles=[];
const pairs=t=>t.split("\n").filter(l=>!l.trim().startsWith("#")&&/(=|→|\t|,|->)/.test(l)).length;
const countG=()=>$("gn").textContent=(pairs($("glossary").value)+gfiles.reduce((n,f)=>n+f.n,0)).toLocaleString("vi-VN");
function idb(mode,fn){return new Promise((ok,no)=>{try{const o=indexedDB.open("bht-dich",1);o.onupgradeneeded=()=>o.result.createObjectStore("kv");o.onerror=()=>no(o.error);
 o.onsuccess=()=>{const t=o.result.transaction("kv",mode),r=fn(t.objectStore("kv"));t.oncomplete=()=>ok(r.result);t.onerror=()=>no(t.error)}}catch(e){no(e)}})}
const saveG=()=>idb("readwrite",s=>s.put(gfiles,"glossary")).catch(()=>say("ust","⚠ Trình duyệt không lưu được danh sách; lần sau cần tải lại.","er"));
function drawG(){$("glist").replaceChildren(...gfiles.map((f,i)=>el("div",{className:"r"},el("span",{className:"mu",textContent:`📄 ${f.name} · ${f.n.toLocaleString("vi-VN")} mục`}),
  el("button",{className:"b",textContent:"Gỡ",onclick:()=>{gfiles.splice(i,1);drawG();saveG()}}))));countG()}
$("glossary").value=store.get("bht_gloss")||"";countG();
$("glossary").oninput=()=>{store.set("bht_gloss",$("glossary").value);countG()};
$("gfile").onchange=async e=>{for(const f of e.target.files){const text=await f.text();
  if(text.includes("\ufffd")){say("ust",`❌ ${f.name}: không phải UTF-8 (Excel: lưu thành “CSV UTF-8”).`,"er");continue}
  gfiles=gfiles.filter(x=>x.name!==f.name);gfiles.push({name:f.name,text,n:pairs(text)})}
 e.target.value="";if(new Blob(gfiles.map(f=>f.text)).size>8<<20){gfiles.pop();say("ust","❌ Tổng glossary vượt 8 MB, file cuối chưa được thêm.","er")}drawG();saveG()};
const gReady=idb("readonly",s=>s.get("glossary")).then(v=>{gfiles=v||[];drawG()}).catch(()=>{});
/* file tải lên đứng trước, ô gõ tay đứng sau nên được ưu tiên khi trùng */
const glossaryBlob=()=>new Blob([...gfiles.map(f=>f.text+"\n"),$("glossary").value],{type:"text/plain"});
$("prov").onchange=()=>$("model").value={gemini:"gemini-3.5-flash-lite",openai:"gpt-5-mini",demo:""}[$("prov").value];
const ai=()=>({provider:$("prov").value,model:$("model").value.trim(),api_key:$("key").value.trim()});
$("test").onclick=async()=>{if($("prov").value=="demo")return say("ast","Chế độ chạy thử không cần key.","ok");say("ast","⏳ …");
 try{say("ast","✅ "+(await json("/api/test-ai",{method:"POST",body:form(ai())})).message,"ok")}catch(e){say("ast","❌ "+e.message,"er")}$("kbox").hidden=false;kShow()};

/* ---- tình trạng key ---- */
const KST={ok:"✅ Đang hoạt động",minute:"⏳ Hết hạn mức tạm thời (429)",day:"⛔ Hết hạn mức ngày",invalid:"❌ Key sai hoặc bị từ chối",busy:"🔥 Máy chủ AI quá tải",net:"📡 Lỗi mạng / quá thời gian chờ",error:"⚠️ Lỗi khác","":"⚪ Chưa dùng"};
const dur=s=>s<60?s+" giây":s<3600?Math.ceil(s/60)+" phút":Math.ceil(s/3600)+" giờ";
let kBusy=false;
async function kShow(){const box=$("kbox");if(box.hidden||kBusy)return;kBusy=true;
 try{const{keys}=await json("/api/key-status",{method:"POST",body:form({model:$("model").value.trim(),api_key:$("key").value.trim()})});
  if(!keys.length){box.replaceChildren(el("div",{className:"st",textContent:"Chưa nhập API key."}));return}
  const row=(cells,tag)=>el("tr",{},...cells.map(c=>el(tag||"td",{textContent:c})));
  const rows=keys.map(k=>{const tr=row([`${k.i} (…${k.tail})`,KST[k.kind]||KST.error,k.wait?"sau "+dur(k.wait):k.kind=="invalid"?"cần thay key":"sẵn sàng",`${k.ok} / ${k.fail}`,k.ago==null?"—":dur(k.ago)+" trước"]);tr.title=k.msg;return tr});
  const ready=keys.filter(k=>!k.wait&&k.kind!="invalid").length;
  box.replaceChildren(el("div",{className:"st",textContent:`${ready}/${keys.length} key sẵn sàng`}),el("table",{},row(["Key","Tình trạng","Thử lại","Được / lỗi","Lần gần nhất"],"th"),...rows),
   el("div",{className:"st",textContent:"Google không cho biết còn bao nhiêu hạn mức; bảng chỉ ghi kết quả các lần gọi từ web này. Hạn mức ngày của Gemini đặt lại lúc nửa đêm giờ Thái Bình Dương (khoảng 14:00–15:00 giờ Việt Nam)."}))
 }catch(e){box.replaceChildren(el("div",{className:"st er",textContent:"Không lấy được tình trạng: "+e.message}))}finally{kBusy=false}}
$("kbtn").onclick=()=>{$("kbox").hidden=!$("kbox").hidden;kShow()};
setInterval(()=>{if(!document.hidden)kShow()},3000);

/* ---- tải file ---- */
const jobs=new Map();
const remember=()=>store.set("bht_jobs",JSON.stringify([...jobs.keys()]));
async function upload(list,mode="translate"){for(const f of list){say("ust",`⏳ Đang đọc ${f.name}… (PDF scan / ảnh cần OCR nên lâu hơn)`);
 try{const j=await json("/api/jobs",{method:"POST",body:form({file:f,src:$("src").value,tgt:$("tgt").value,glossary_file:(await gReady,glossaryBlob()),domain:$("domain").value,style:$("style").value,mode})});
  jobs.set(j.id,j);remember();if(mode=="bitext"){draw();
   if($("prov").value!="demo"&&!$("key").value.trim())say("ust",`✓ Đã đọc ${j.name}. Nhập API key ở bước 2 rồi bấm “Lọc glossary” ở bước 3.`,"ok");
   else{say("ust",`✓ Đã đọc ${j.name}: ${j.total} đoạn. Đang lọc glossary…`,"ok");await act(()=>json(`/api/jobs/${j.id}/terms/scan`,{method:"POST",body:form(ai())}))}}
  else{say("ust",`✓ ${j.name}: ${j.total} đoạn · ${j.units.length} ${j.type=="pdf"?"trang":"phần"}. Bấm “Dịch” ở bước 3.`,"ok");draw();open_(j.id)}}
 catch(e){say("ust",`❌ ${f.name}: ${e.message}`,"er")}}}
$("files").onchange=e=>{upload([...e.target.files]);e.target.value=""};
$("bifiles").onchange=e=>{upload([...e.target.files],"bitext");e.target.value=""};
const drop=$("drop");
["dragenter","dragover"].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.add("over")}));
["dragleave","drop"].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.remove("over")}));
drop.addEventListener("drop",e=>upload([...e.dataTransfer.files]));
window.addEventListener("dragover",e=>e.preventDefault());window.addEventListener("drop",e=>e.preventDefault());

/* ---- tạo glossary ---- */
let glid=null;
async function openGl(id){glid=id;const j=jobs.get(id);$("gl").hidden=false;$("glname").textContent=j.name;say("glmsg","");
 try{const list=await json(`/api/jobs/${id}/terms`);if(glid!==id)return;const bi=j.mode=="bitext";$("gluse").hidden=bi;$("glredo").parentElement.hidden=bi;
  $("gltext").value=list.map(t=>(t.unsure?"# ? ":"")+`${t.s} = ${t.t}`+(t.alt&&t.alt.length?`\n#    cách dịch khác: ${t.alt.join(" | ")}`:"")).join("\n");
  const doubt=list.filter(t=>t.unsure).length;if(bi)say("glmsg",doubt?`${doubt} mục có dấu “# ?” là dịch thoáng, chưa được dùng. Muốn dùng thì xoá “# ? ” ở đầu dòng.`:"");
  say("glinfo",list.length?`${list.length.toLocaleString("vi-VN")} mục`+(j.term_done<j.term_total?` · mới quét ${j.term_done}/${j.term_total} phần`:""):"Chưa tìm được mục nào.");$("gl").scrollIntoView({behavior:"smooth"})}
 catch(e){say("glmsg","❌ "+e.message,"er")}}
const glPairs=()=>$("gltext").value.split("\n").filter(l=>!l.trim().startsWith("#")).map(l=>{const i=l.indexOf("=");return i<0?null:[l.slice(0,i).trim(),l.slice(i+1).trim()]}).filter(p=>p&&p[0]&&p[1]);
function saveFile(name,text){const u=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));el("a",{href:u,download:name}).click();setTimeout(()=>URL.revokeObjectURL(u),5000)}
const glName=ext=>`Glossary ${jobs.get(glid).name.replace(/\.[^.]+$/,"")}.${ext}`;
const csvCell=v=>/[",\n]/.test(v)?`"${v.replace(/"/g,'""')}"`:v;
function glSave(ext){const p=glPairs();if(!p.length)return say("glmsg","Danh sách trống.","er");
 saveFile(glName(ext),ext=="csv"?"\ufeff"+p.map(x=>x.map(csvCell).join(",")).join("\r\n"):p.map(x=>x.join(" = ")).join("\n"));say("glmsg",`✅ Đã tải ${p.length} mục.`,"ok")}
$("glcsv").onclick=()=>glSave("csv");$("gltxt").onclick=()=>glSave("txt");
$("glclose").onclick=()=>{$("gl").hidden=true;glid=null};
$("glkeep").onclick=async()=>{const p=glPairs();if(!p.length)return say("glmsg","Danh sách trống.","er");await gReady;
 const name=glName("txt"),text=p.map(x=>x.join(" = ")).join("\n");gfiles=gfiles.filter(f=>f.name!==name);gfiles.push({name,text,n:p.length});drawG();await saveG();
 say("glmsg",`✅ Đã thêm ${p.length} mục vào mục “📖 Thuật ngữ” ở bước 1. Các tài liệu tải lên sau sẽ dùng danh sách này.`,"ok")};
$("gluse").onclick=async()=>{try{const r=await send("POST",`/api/jobs/${glid}/glossary`,{text:$("gltext").value,retranslate:$("glredo").checked});
 jobs.set(glid,r);draw();if(cur==glid)show();say("glmsg",`✅ Đã áp dụng (${r.added} mục mới hoặc thay đổi)`+(r.redo?` · ${r.redo} đoạn cần dịch lại: bấm ▶ Tiếp tục ở bước 3.`:"."),"ok")}catch(e){say("glmsg","❌ "+e.message,"er")}};

/* ---- tiến độ ---- */
async function act(f){try{const j=await f();if(j&&j.id){jobs.set(j.id,j);draw()}}catch(e){say("ust","❌ "+e.message,"er")}}
function draw(){const box=$("jobs");box.replaceChildren();if(!jobs.size)box.append(el("div",{className:"st",textContent:"Chưa có tài liệu nào."}));
 for(const j of jobs.values()){if(j.mode=="bitext"){box.append(bitextCard(j));continue}const run=j.status=="running",hling=run&&j.task=="highlight",scan=run&&j.task=="glossary",pct=scan?Math.round(j.term_done/(j.term_total||1)*100):hling?Math.round(j.hl_done/(j.hl_total||1)*100):j.total?Math.round(j.done/j.total*100):0;
  const btn=(t,fn,cls="")=>el("button",{className:"b "+cls,textContent:t,onclick:fn});
  const acts=el("div",{className:"r"},j.status=="done"&&j.provider!="demo"?"":run?btn("⏸ Tạm dừng",()=>act(()=>json(`/api/jobs/${j.id}/pause`,{method:"POST"}))):
     btn(j.done&&j.done<j.total?"▶ Tiếp tục":"▶ Dịch",()=>act(()=>json(`/api/jobs/${j.id}/start`,{method:"POST",body:form(ai())})),"pr"),
   btn("👁 Xem / sửa",()=>open_(j.id)));
  if(!run)acts.append(btn("📚 Tạo glossary",()=>act(()=>json(`/api/jobs/${j.id}/terms/scan`,{method:"POST",body:form(ai())}))));
  if(!run&&(j.term_count||j.done))acts.append(btn("📋 Xem glossary",()=>openGl(j.id)));
  if(!run&&j.done)acts.append(btn("🖍 Highlight ý chính",()=>act(()=>json(`/api/jobs/${j.id}/highlight`,{method:"POST",body:form({...ai(),level:$("hllevel").value})}))));
  if(j.done){const fm={pdf:["pdf","docx","md"],image:["png","pdf","docx","md"],docx:["docx","md"],epub:["epub","docx","azw3","mobi","md"]}[j.type].filter(x=>j.kindle||!["azw3","mobi"].includes(x));
   fm.forEach(x=>acts.append(btn("⬇ "+(x=="docx"?"Word":x.toUpperCase()),()=>download(j,x))))}
  if(!run&&j.tgt=="vi"){const c=j.style=="catholic";acts.append(btn(c?"Đổi sang thông thường":"✝ Đổi sang Công giáo",()=>{if(j.done&&!confirm("Bản dịch hiện có (kể cả chỗ đã sửa tay) sẽ bị xoá để dịch lại theo phong cách mới. Tiếp tục?"))return;
   act(()=>json(`/api/jobs/${j.id}/style`,{method:"POST",body:form({style:c?"general":"catholic"})}))}))}
  acts.append(btn("🗑",()=>confirm(`Xoá “${j.name}”?`)&&act(async()=>{await api(`/api/jobs/${j.id}`,{method:"DELETE"});jobs.delete(j.id);remember();if(cur==j.id){$("view").hidden=true;cur=null}if(glid==j.id){$("gl").hidden=true;glid=null}draw()})));
  const units=el("div",{className:"units"},...j.units.map((u,i)=>el("span",{className:u.total&&u.done==u.total?"ok":"",title:u.label,textContent:(j.type=="pdf"?"Tr.":"P.")+(i+1)+` ${u.done}/${u.total}`})));
  box.append(el("div",{className:"job"},el("div",{className:"t",textContent:j.name}),
   el("div",{className:"mu",textContent:`${LANGS[j.src]} → ${LANGS[j.tgt]} · `+(j.style=="catholic"&&j.tgt=="vi"?"✝ Công giáo · ":"")+`${scan?`📚 Đang lọc thuật ngữ ${j.term_done}/${j.term_total} · ${j.term_count} mục`:hling?`🖍 Đang highlight ${j.hl_done}/${j.hl_total}`:STATUS[j.status]} · ${j.done}/${j.total} đoạn (${pct}%)`+(j.hl_count?` · 🖍 ${j.hl_count} ý`:"")+(j.provider=="demo"?" · CHẠY THỬ, chưa phải bản dịch thật":"")}),
   el("div",{className:"bar"},el("i",{style:`width:${pct}%`})),units,...(j.error?[el("div",{className:"st er",textContent:j.error})]:[]),acts))}}
function bitextCard(j){const run=j.status=="running",pct=j.term_total?Math.round(j.term_done/j.term_total*100):0;
 const btn=(t,fn,cls="")=>el("button",{className:"b "+cls,textContent:t,onclick:fn});
 const acts=el("div",{className:"r"},run?btn("⏸ Tạm dừng",()=>act(()=>json(`/api/jobs/${j.id}/pause`,{method:"POST"}))):
   btn(j.term_done&&j.term_done<j.term_total?"▶ Tiếp tục lọc":"📚 Lọc glossary",()=>act(()=>json(`/api/jobs/${j.id}/terms/scan`,{method:"POST",body:form(ai())})),"pr"));
 if(!run&&j.term_count)acts.append(btn("📋 Xem glossary",()=>openGl(j.id)));
 acts.append(btn("🗑",()=>confirm(`Xoá “${j.name}”?`)&&act(async()=>{await api(`/api/jobs/${j.id}`,{method:"DELETE"});jobs.delete(j.id);remember();if(glid==j.id){$("gl").hidden=true;glid=null}draw()})));
 return el("div",{className:"job"},el("div",{className:"t",textContent:"🔀 "+j.name}),
  el("div",{className:"mu",textContent:`Song ngữ ${LANGS[j.src]} – ${LANGS[j.tgt]} · ${run?"⏳ Đang lọc":STATUS[j.status]} · ${j.term_done}/${j.term_total||"?"} phần · ${j.term_count} mục`+(j.error?` · ${j.error}`:"")}),
  el("div",{className:"bar"},el("i",{style:`width:${pct}%`})),acts)}
async function download(j,fmt){say("ust","⏳ Đang đóng gói "+fmt.toUpperCase()+"…");
 try{const r=await api(`/api/jobs/${j.id}/download?fmt=${fmt}`);const m=(r.headers.get("Content-Disposition")||"").match(/UTF-8''(.+)$/);
  const u=URL.createObjectURL(await r.blob());el("a",{href:u,download:m?decodeURIComponent(m[1]):"ban-dich."+fmt}).click();setTimeout(()=>URL.revokeObjectURL(u),5000);say("ust","✅ Đã tải xuống.","ok")}
 catch(e){say("ust","❌ "+e.message,"er")}}
setInterval(async()=>{for(const j of[...jobs.values()]){if(j.status!="running")continue;
 try{const n=await json("/api/jobs/"+j.id);jobs.set(j.id,n);if(n.task=="glossary"&&n.status!="running"&&n.term_count)openGl(j.id);if(n.task=="highlight"&&n.status!="running"){n.settings.highlight=true;if(cur==j.id)$("highlight").checked=true}draw();if(cur==j.id&&$("editor").hidden&&(n.status!="running"||n.units[unit].done!=j.units[unit].done||n.hl_done!=j.hl_done))show()}catch(e){}}},1500);

/* ---- xem trước ---- */
let cur=null,unit=0,mode="side",seq=0,editing=null;
const isPage=()=>["pdf","image"].includes(jobs.get(cur).type);
function open_(id){cur=id;unit=0;const j=jobs.get(id);$("view").hidden=false;$("editor").hidden=true;$("vname").textContent=j.name;
 $("unit").replaceChildren(...j.units.map((u,i)=>el("option",{value:i,textContent:isPage()?u.label:`${i+1}. ${u.label}`})));
 for(const k of["font_scale","min_font","line_height","overflow"])$(k).value=j.settings[k];$("bilingual").checked=j.settings.bilingual;$("highlight").checked=j.settings.highlight!==false;
 $("pdfctl").hidden=!isPage();$("focusw").hidden=isPage();outputs();setMode(mode)}
const outputs=()=>{$("o_font_scale").value=Math.round($("font_scale").value*100)+"%";$("o_line_height").value=$("line_height").value};
for(const k of["font_scale","min_font","line_height","overflow","bilingual","highlight"]){$(k).oninput=outputs;$(k).onchange=async()=>{
 const j=jobs.get(cur);try{j.settings=await send("POST",`/api/jobs/${cur}/settings`,{[k]:$(k).type=="checkbox"?$(k).checked:$(k).value});if(k!="bilingual")show()}catch(e){say("ust","❌ "+e.message,"er")}}}
function setMode(m){mode=m;document.querySelectorAll("#modes button").forEach(b=>b.classList.toggle("on",b.dataset.m==m));$("opw").hidden=!(m=="overlay"&&isPage());show()}
document.querySelectorAll("#modes button").forEach(b=>b.onclick=()=>setMode(b.dataset.m));
function marked(s){const box=el("div",{className:"b2"});const text=(s.tr||"— chưa dịch —");if(!$("highlight").checked||!s.hl.length){box.textContent=text;return box}
 const plain=text.replace(/<\/?[gx]\d+\s*\/?>/g,"").normalize("NFC");let at=0;
 for(const q of s.hl){const i=plain.indexOf(q,at);if(i<0)continue;box.append(plain.slice(at,i),el("mark",{textContent:q}));at=i+q.length}box.append(plain.slice(at));return box}
$("focus").onchange=()=>$("stage").classList.toggle("focus",$("focus").checked);
const go=n=>{unit=Math.max(0,Math.min(jobs.get(cur).units.length-1,n));$("editor").hidden=true;show()};
$("prev").onclick=()=>go(unit-1);$("next").onclick=()=>go(unit+1);$("unit").onchange=()=>go(+$("unit").value);
$("opacity").oninput=()=>document.querySelectorAll("img.over").forEach(i=>i.style.opacity=$("opacity").value);

async function pageImg(id,n,tr,part=0){const r=await api(`/api/jobs/${id}/page/${n}?translated=${tr}&part=${part}&t=${Date.now()}`);
 return{url:URL.createObjectURL(await r.blob()),info:JSON.parse(r.headers.get("X-Layout"))}}
let urls=[];
async function show(){if(!cur)return;const my=++seq,id=cur,n=unit;$("unit").value=n;$("pinfo").textContent="⏳";
 try{const segs=await json(`/api/jobs/${id}/segments?unit=${n}`);
  if(!isPage()){if(my!=seq)return;$("stage").replaceChildren(...segs.map(s=>el("div",{className:`row ${s.kind}${mode=="only"?" only":""}`,onclick:()=>edit(s)},
     el("div",{className:"a",textContent:s.text}),marked(s))));$("pinfo").textContent=`${segs.length} đoạn · bấm vào đoạn để sửa`;return}
  const tr=await pageImg(id,n,true),made=[tr.url];let orig=null;if(mode!="only"){orig=await pageImg(id,n,false);made.push(orig.url)}
  const extra=[];for(let p=1;p<tr.info.parts;p++){const x=await pageImg(id,n,true,p);made.push(x.url);extra.push(x.url)}
  if(my!=seq)return made.forEach(URL.revokeObjectURL);urls.forEach(URL.revokeObjectURL);urls=made;
  const sheet=(src,boxes,under)=>{const s=el("div",{className:"sheet"},el("img",{src:under||src,alt:""}));
   if(under){s.append(el("img",{src,alt:"",className:"over",style:`opacity:${$("opacity").value}`}))}
   for(const b of boxes){const seg=segs.find(x=>x.id==b.id),[x0,y0,x1,y1]=b.box,{w,h}=tr.info;
    s.append(el("div",{className:"box "+b.flag,title:`${b.size} pt${b.flag?" · "+b.flag:""}`,onclick:()=>edit(seg,b.size),style:`left:${x0/w*100}%;top:${y0/h*100}%;width:${(x1-x0)/w*100}%;height:${(y1-y0)/h*100}%`}))}return s};
  const fig=(cap,node)=>el("figure",{},el("figcaption",{textContent:cap}),node);
  const figs=mode=="side"?[fig("Bản gốc",sheet(orig.url,[])),fig("Bản dịch",sheet(tr.url,tr.info.boxes))]:
    mode=="overlay"?[fig("Chồng lớp: kéo thanh trượt để so với bản gốc",sheet(tr.url,tr.info.boxes,orig.url))]:[fig("Bản dịch",sheet(tr.url,tr.info.boxes))];
  extra.forEach(u=>figs.push(fig("Trang tiếp (phần tràn)",sheet(u,[]))));
  $("stage").replaceChildren(el("div",{className:"pages"+(mode=="side"?"":" one")},...figs));
  const bad=tr.info.boxes.filter(b=>b.flag=="below_min").length;
  $("pinfo").textContent=`${n+1}/${jobs.get(id).units.length} · bấm vào khối chữ để sửa`+(bad?` · ${bad} khối phải thu dưới cỡ tối thiểu (viền đỏ)`:"")}
 catch(e){if(my==seq)$("pinfo").textContent="❌ "+e.message}}

function edit(s,size){editing=s;$("editor").hidden=false;$("eid").textContent="#"+(s.id+1)+(size?` · đang dùng ${size} pt`:"");$("esrc").textContent=s.text;$("etr").value=s.tr;
 $("esize").value=s.size_override||"";$("esize").parentElement.hidden=!isPage()}
$("eclose").onclick=()=>$("editor").hidden=true;
$("esave").onclick=async()=>{try{const body={tr:$("etr").value};if(isPage())body.size=$("esize").value;await send("PATCH",`/api/jobs/${cur}/segments/${editing.id}`,body);
 $("editor").hidden=true;jobs.set(cur,await json("/api/jobs/"+cur));draw();show()}catch(e){say("ust","❌ "+e.message,"er")}};

(async()=>{for(const id of JSON.parse(store.get("bht_jobs")||"[]")){try{jobs.set(id,await json("/api/jobs/"+id))}catch(e){}}remember();draw()})();
