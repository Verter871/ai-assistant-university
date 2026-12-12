/* Browser-bound profile: server storage, CSRF protected edits, plain-text rendering. */
(() => {
 "use strict";
 const trigger=document.getElementById("studentProfileButton");
 const dialog=document.getElementById("studentProfileDialog");
 if(!trigger || !dialog) return;
 const form=document.getElementById("studentProfileForm");
 const fields=document.getElementById("studentProfileFields");
 const save=document.getElementById("studentProfileSave");
 const clear=document.getElementById("studentProfileClear");
 const close=document.getElementById("studentProfileClose");
 const status=document.getElementById("studentProfileStatus");
 const group=document.getElementById("profileGroup");
 const names=["full_name","group_name","email","student_id","library_id","pass_id"];
 let profile=Object.fromEntries(names.map(name=>[name,""]));
 let csrf="",loaded=false,busy=false,loading=null;
 function message(text,error=false) {
   status.textContent=text;
   status.classList.toggle("error",error);
 }
 function controls() {
   fields.disabled=busy || !loaded;
   save.disabled=busy || !loaded;
   clear.disabled=busy || !loaded || !profile.full_name;
   close.disabled=busy;
   save.textContent=busy ? "Сохраняю..." : "Сохранить";
 }
 function paint(value) {
   profile=Object.fromEntries(names.map(name=>[name,typeof value?.[name]==="string"?value[name]:""]));
   document.querySelectorAll("[data-profile-field]").forEach(node=>{
     const text=profile[node.dataset.profileField] || "";
     node.textContent=text ? (node.dataset.prefix || "")+text : node.dataset.empty || "Не указано";
     node.title=node.textContent;
   });
   const saved=Boolean(profile.full_name && profile.group_name);
   document.querySelectorAll("[data-profile-state]").forEach(node=>{node.textContent=saved?"Данные профиля":"Заполни профиль";});
   const deck=document.getElementById("walletDeck");
   if(deck) {
     deck.dataset.profileSaved=String(saved);
     const labels={pass:"Пропуск в кампус",library:"Библиотечная карта",student:"Студенческий билет"};
     deck.querySelectorAll("[data-wallet-card]").forEach(card=>card.setAttribute("aria-label",labels[card.dataset.walletCard]+(saved?", "+profile.full_name+", "+profile.group_name:". Данные пока не заполнены")));
   }
   document.getElementById("profileTriggerName").textContent=profile.full_name || "Мой профиль";
   document.getElementById("profileTriggerGroup").textContent=profile.group_name || "Указать данные";
   const initials=profile.full_name.split(/\s+/).filter(Boolean).slice(0,2).map(part=>part[0]).join("").toUpperCase();
   const avatar=document.getElementById("profileTriggerAvatar");
   avatar.textContent=initials || "";
   if(!initials) {
     const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
     svg.setAttribute("viewBox","0 0 24 24");svg.classList.add("icon");
     const use=document.createElementNS("http://www.w3.org/2000/svg","use");
     use.setAttribute("href","#i-person");svg.appendChild(use);avatar.appendChild(svg);
   }
   trigger.setAttribute("aria-label",saved?"Открыть профиль: "+profile.full_name+", "+profile.group_name:"Открыть и заполнить профиль");
   controls();
 }
 function fill() {for(const name of names) form.elements.namedItem(name).value=profile[name];}
 async function fetchJSON(method="GET",data=null) {
   const options={method,credentials:"same-origin",cache:"no-store",headers:{}};
   if(method!=="GET") options.headers["X-CSRF-Token"]=csrf;
   if(data!==null) {options.headers["Content-Type"]="application/json";options.body=JSON.stringify(data);}
   const response=await fetch("/api/profile",options);
   const payload=await response.json();
   if(!response.ok) throw new Error(payload.error || "Не удалось открыть профиль.");
   return payload;
 }
 async function load() {
   if(loading) return loading;
   loaded=false;controls();message("Загружаю профиль...");
   loading=(async()=>{
     try {
       const data=await fetchJSON();
       csrf=data.csrf_token;
       group.replaceChildren();
       const empty=document.createElement("option");empty.value="";empty.textContent="Выбери группу";group.appendChild(empty);
       for(const name of data.groups) {const option=document.createElement("option");option.value=name;option.textContent=name;group.appendChild(option);}
       if(data.profile.group_name && !data.groups.includes(data.profile.group_name)) {
         const old=document.createElement("option");old.value=data.profile.group_name;old.textContent=data.profile.group_name+" (нет в расписании)";group.appendChild(old);
       }
       loaded=true;paint(data.profile);fill();message("");
       return true;
     } catch(error) {message(error.message || "Не удалось загрузить профиль.",true);return false;}
     finally {loading=null;controls();}
   })();
   return loading;
 }
 trigger.addEventListener("click",async()=>{
   dialog.showModal();
   if(loaded) fill();
   await load();
 });
 close.addEventListener("click",()=>dialog.close());
 dialog.addEventListener("cancel",event=>{if(busy) event.preventDefault();});
 dialog.addEventListener("click",event=>{
   if(busy || event.target!==dialog) return;
   const box=dialog.getBoundingClientRect();
   if(event.clientX<box.left || event.clientX>box.right || event.clientY<box.top || event.clientY>box.bottom) dialog.close();
 });
 form.addEventListener("submit",async event=>{
   event.preventDefault();
   if(busy || !loaded || !form.reportValidity()) return;
   const values=Object.fromEntries(names.map(name=>[name,form.elements.namedItem(name).value.trim()]));
   busy=true;controls();message("");
   try {
     const data=await fetchJSON("PUT",values);
     paint(data.profile);fill();message("Профиль сохранён.");dialog.close();
   } catch(error) {message(error.message || "Не удалось сохранить профиль.",true);}
   finally {busy=false;controls();}
 });
 clear.addEventListener("click",async()=>{
   if(busy || !loaded) return;
   busy=true;controls();message("");
   try {const data=await fetchJSON("DELETE");paint(data.profile);fill();message("Профиль очищен.");}
   catch(error) {message(error.message || "Не удалось очистить профиль.",true);}
   finally {busy=false;controls();}
 });
 load();
})();
