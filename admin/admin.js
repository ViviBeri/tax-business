(function () {
"use strict";
const storageKey="kvb-admin-demo-enquiries-v1";
const seed=[
{id:1,name:"Sample Bakery",service:"FSSAI",status:"New",date:"30 Nov 2026"},
{id:2,name:"Demo Traders",service:"GST",status:"In progress",date:"29 Nov 2026"},
{id:3,name:"Sample Consultancy",service:"Income Tax / ITR",status:"Completed",date:"28 Nov 2026"},
{id:4,name:"Demo Foods",service:"FSSAI",status:"In progress",date:"27 Nov 2026"},
{id:5,name:"Example Retail",service:"MSME / Udyam",status:"New",date:"26 Nov 2026"},
{id:6,name:"Sample Services",service:"GST",status:"Completed",date:"25 Nov 2026"},
{id:7,name:"Demo Studio",service:"PAN",status:"New",date:"24 Nov 2026"},
{id:8,name:"Example Works",service:"Business Registration",status:"In progress",date:"23 Nov 2026"}];
const $=id=>document.getElementById(id);
let records=load();
function load(){try{const data=JSON.parse(localStorage.getItem(storageKey)||"null");return Array.isArray(data)?data:seed.slice()}catch(_){return seed.slice()}}
function persist(){try{localStorage.setItem(storageKey,JSON.stringify(records))}catch(_){window.alert("Browser storage is unavailable. The sample change was not saved.")}}
function esc(value){return String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function badge(status){return '<span class="status '+status.toLowerCase().replace(/\s+/g,"-")+'">'+esc(status)+'</span>'}
function rows(items,actions){return items.map(x=>'<tr><td>'+esc(x.name)+'</td><td>'+esc(x.service)+'</td><td>'+badge(x.status)+'</td><td>'+esc(x.date)+'</td>'+(actions?'<td><select aria-label="Change status for '+esc(x.name)+'" data-status-id="'+x.id+'"><option '+(x.status==="New"?"selected":"")+'>New</option><option '+(x.status==="In progress"?"selected":"")+'>In progress</option><option '+(x.status==="Completed"?"selected":"")+'>Completed</option></select></td>':"")+'</tr>').join("")}
function render(){const total=records.length;const fresh=records.filter(x=>x.status==="New").length;const progress=records.filter(x=>x.status==="In progress").length;const done=records.filter(x=>x.status==="Completed").length;$("metricTotal").textContent=String(total).padStart(2,"0");$("metricNew").textContent=String(fresh).padStart(2,"0");$("metricProgress").textContent=String(progress).padStart(2,"0");$("metricDone").textContent=String(done).padStart(2,"0");$("navLeadCount").textContent=String(fresh);$("recentRows").innerHTML=rows(records.slice(0,5),false);renderTable();renderMix();renderServices();renderReport()}
function renderTable(){const query=$("searchInput").value.trim().toLowerCase();const status=$("statusFilter").value;const found=records.filter(x=>(status==="all"||x.status===status)&&(x.name.toLowerCase().includes(query)||x.service.toLowerCase().includes(query)));$("allRows").innerHTML=rows(found,true);$("emptyState").hidden=found.length>0}
function renderMix(){const counts={};records.forEach(x=>{counts[x.service]=(counts[x.service]||0)+1});$("serviceMix").innerHTML=Object.entries(counts).sort((a,b)=>b[1]-a[1]).map(([name,count])=>'<div class="mix-row"><span>'+esc(name)+'</span><div class="mix-track"><span style="width:'+Math.round(count/Math.max(records.length,1)*100)+'%"></span></div><b>'+count+'</b></div>').join("")}
function renderServices(){const services=["GST","Income Tax / ITR","FSSAI","MSME / Udyam","PAN","Trademark","Digital Signature","Business Registration"];$("serviceCards").innerHTML=services.map(name=>'<article class="service-card"><b>'+name+'</b><p>Service category listed on the public KVB ENTERPRISES website.</p></article>').join("")}
function renderReport(){const groups=["New","In progress","Completed"];$("reportBars").innerHTML=groups.map(name=>{const count=records.filter(x=>x.status===name).length;const width=records.length?Math.round(count/records.length*100):0;return '<div class="report-row"><b>'+name+'</b><div class="report-track"><span style="width:'+width+'%"></span></div><span>'+count+'</span></div>'}).join("")}
function syncSidebar(){const sidebar=$("sidebar");const isMobile=window.matchMedia("(max-width:700px)").matches;const isOpen=sidebar.classList.contains("open");sidebar.inert=isMobile&&!isOpen;if(isMobile)sidebar.setAttribute("aria-hidden",String(!isOpen));else sidebar.removeAttribute("aria-hidden");$("menuToggle").setAttribute("aria-expanded",String(isMobile&&isOpen))}
function closeSidebar(focusTarget=$("menuToggle")){const sidebar=$("sidebar");const wasOpen=sidebar.classList.contains("open");sidebar.classList.remove("open");syncSidebar();if(wasOpen&&window.matchMedia("(max-width:700px)").matches&&focusTarget&&focusTarget.isConnected&&!focusTarget.disabled)focusTarget.focus()}
function showView(name){document.querySelectorAll(".view").forEach(v=>v.classList.toggle("active",v.id==="view-"+name));document.querySelectorAll(".nav-item").forEach(b=>b.classList.toggle("active",b.dataset.view===name));const active=document.querySelector('.nav-item[data-view="'+name+'"]');$("pageTitle").textContent=active?active.dataset.label:"Overview";closeSidebar($("pageTitle"))}
function openDialog(){$("leadDialog").showModal()}
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>showView(b.dataset.view)));
document.querySelectorAll("[data-goto]").forEach(b=>b.addEventListener("click",()=>showView(b.dataset.goto)));
$("newLead").addEventListener("click",openDialog);$("newLeadTop").addEventListener("click",openDialog);
$("searchInput").addEventListener("input",renderTable);$("statusFilter").addEventListener("change",renderTable);
$("allRows").addEventListener("change",event=>{const select=event.target.closest("[data-status-id]");if(!select)return;const record=records.find(x=>x.id===Number(select.dataset.statusId));if(!record)return;const changedId=record.id;record.status=select.value;persist();render();const replacement=$("allRows").querySelector('[data-status-id="'+changedId+'"]');(replacement||$("statusFilter")).focus()});
const nameInput=$("leadForm").elements.namedItem("name");nameInput.addEventListener("input",()=>{if(nameInput.value.trim())nameInput.setCustomValidity("")});
$("leadForm").addEventListener("submit",event=>{event.preventDefault();const data=new FormData(event.currentTarget);const name=String(data.get("name")||"").trim();const service=String(data.get("service")||"");if(!name){nameInput.setCustomValidity("Enter a display name without only spaces.");nameInput.reportValidity();nameInput.focus();return}nameInput.setCustomValidity("");if(!service)return;records.unshift({id:Date.now(),name,service,status:String(data.get("status")||"New"),date:new Date().toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"})});persist();event.currentTarget.reset();$("leadDialog").close();render();showView("enquiries")});
$("closeLead").addEventListener("click",()=>$("leadDialog").close());$("cancelLead").addEventListener("click",()=>$("leadDialog").close());
$("leadDialog").addEventListener("click",event=>{if(event.target===$("leadDialog"))$("leadDialog").close()});
$("menuToggle").addEventListener("click",()=>{if($("sidebar").classList.contains("open")){closeSidebar();return}$("sidebar").classList.add("open");syncSidebar();document.querySelector(".nav-item.active")?.focus()});
window.addEventListener("resize",syncSidebar);document.addEventListener("keydown",event=>{const sidebar=$("sidebar");if(!sidebar.classList.contains("open")||!window.matchMedia("(max-width:700px)").matches)return;if(event.key==="Escape"){closeSidebar();return}if(event.key==="Tab"){const focusable=[...sidebar.querySelectorAll('a[href],button:not([disabled])')];const first=focusable[0],last=focusable[focusable.length-1];if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}}});
syncSidebar();render();
}());
