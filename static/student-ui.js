/* Student page: chat search, themes and existing service actions. No drawers or focus locks. */
(() => {
 "use strict";
 const html=document.documentElement;
 const input=document.getElementById("messageInput");
 function applyTheme(theme) {
   const value=theme==="light" ? "light" : "dark";
   html.dataset.theme=value;
   document.getElementById("darkTheme").setAttribute("aria-pressed",String(value==="dark"));
   document.getElementById("lightTheme").setAttribute("aria-pressed",String(value==="light"));
   const color=document.querySelector('meta[name="theme-color"]');
   if(color) color.content=value==="dark" ? "#13141e" : "#f4f4f8";
   try{localStorage.setItem("magic-theme-ref2",value);}catch{}
 }
 document.getElementById("darkTheme").addEventListener("click",()=>applyTheme("dark"));
 document.getElementById("lightTheme").addEventListener("click",()=>applyTheme("light"));
 window.addEventListener("storage",e=>{if(e.key==="magic-theme-ref2") applyTheme(e.newValue);});
 applyTheme(html.dataset.theme);
 document.querySelectorAll("[data-focus-input]").forEach(b=>b.addEventListener("click",()=>input.focus()));
 const search=document.getElementById("chatSearch");
 const messages=document.getElementById("messages");
 const empty=document.getElementById("searchEmpty");
 const status=document.getElementById("searchStatus");
 function filterChat() {
   const value=search.value.trim().toLocaleLowerCase("ru");
   let found=0;
   for(const message of messages.querySelectorAll(".message")) {
     const hit=!value || message.textContent.toLocaleLowerCase("ru").includes(value);
     message.hidden=!hit;
     if(hit) found++;
   }
   status.textContent=value ? "Найдено сообщений: "+found : "";
   empty.hidden=!value || found>0;
 }
 search.addEventListener("input",filterChat);
 search.addEventListener("keydown",e=>{
   if(e.key==="Escape"){search.value="";filterChat();input.focus();}
 });
 new MutationObserver(filterChat).observe(messages,{childList:true,subtree:true,characterData:true});
 document.querySelectorAll("[data-prompt]").forEach(b=>b.addEventListener("click",()=>{
   if(isLoading) return;
   search.value="";filterChat();
   setMode("ai");
   sendMessage(b.dataset.prompt);
 }));
 document.querySelectorAll("[data-human-mode]").forEach(b=>b.addEventListener("click",()=>{
   if(isLoading) return;
   search.value="";filterChat();
   setMode("human");
 }));
 filterChat();
})();
