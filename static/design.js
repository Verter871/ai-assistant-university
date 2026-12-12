/* Shared interface controls; no student authentication or personal-data storage. */
(() => {
 "use strict";
 const html = document.documentElement, body = document.body;
 const sidebar = document.getElementById("appSidebar");
 const rail = document.getElementById("servicesRail");
 const scrim = document.querySelector(".sidebar-scrim");
 const menuButtons = [...document.querySelectorAll("[data-menu-toggle]")];
 const railButtons = [...document.querySelectorAll("[data-rail-toggle]")];
 let drawer = null, returnFocus = null;
 const mobile = () => matchMedia("(max-width:760px)").matches;
 function closeDrawer(restore = true) {
   body.classList.remove("menu-open","rail-open");
   if (scrim) scrim.hidden = true;
   menuButtons.concat(railButtons).forEach(b => b.setAttribute("aria-expanded","false"));
   document.querySelectorAll("[data-drawer-inert]").forEach(el => { el.inert = false; el.removeAttribute("data-drawer-inert"); });
   drawer = null;
   if (restore && returnFocus?.isConnected && returnFocus.getClientRects().length) returnFocus.focus();
   returnFocus = null;
 }
 function inert(el) { if (el) { el.inert = true; el.setAttribute("data-drawer-inert",""); } }
 function openDrawer(kind) {
   const container = kind === "menu" ? sidebar : rail;
   if (!container || !scrim) return;
   if (drawer === container) { closeDrawer(); return; }
   closeDrawer(false);
   returnFocus = document.activeElement;
   drawer = container;
   body.classList.add(kind === "menu" ? "menu-open" : "rail-open");
   scrim.hidden = false;
   (kind === "menu" ? menuButtons : railButtons).forEach(b => b.setAttribute("aria-expanded","true"));
   if (kind === "menu") inert(body.querySelector(".app>.main,.layout>.main"));
   else {
     inert(document.querySelector(".reference-topbar"));
     inert(document.querySelector(".conversation"));
     if (mobile()) inert(sidebar);
   }
   container.focus();
 }
 menuButtons.forEach(b => b.addEventListener("click", () => openDrawer("menu")));
 railButtons.forEach(b => b.addEventListener("click", () => openDrawer("rail")));
 document.querySelectorAll("[data-close-menu]").forEach(b => b.addEventListener("click", () => closeDrawer()));
 document.addEventListener("keydown", e => {
   if (!drawer) return;
   if (e.key === "Escape") { closeDrawer(); return; }
   if (e.key !== "Tab") return;
   const targets = [...drawer.querySelectorAll("button:not(:disabled),a[href],input,select,[tabindex='0']")].filter(el => el.getClientRects().length);
   if (!targets.length) { e.preventDefault(); return; }
   const first=targets[0],last=targets[targets.length-1],active=document.activeElement;
   if (e.shiftKey && (active === first || active === drawer)) { e.preventDefault(); last.focus(); }
   else if (!e.shiftKey && (active === last || active === drawer)) { e.preventDefault(); first.focus(); }
 });
 ["(max-width:760px)","(max-width:1050px)"].forEach(query => matchMedia(query).addEventListener("change", () => closeDrawer()));
 function theme(value) {
   html.dataset.theme = value;
   document.querySelectorAll("[data-theme-choice]").forEach(b => b.setAttribute("aria-pressed",String(b.dataset.themeChoice === value)));
   document.getElementById("darkTheme")?.setAttribute("aria-pressed",String(value === "dark"));
   document.getElementById("lightTheme")?.setAttribute("aria-pressed",String(value === "light"));
   const color = document.querySelector('meta[name="theme-color"]');
   if (color) color.content = value === "dark" ? "#13141e" : "#f4f4f8";
   try { localStorage.setItem("magic-theme-ref2",value); } catch {}
 }
 document.querySelectorAll("[data-theme-choice]").forEach(b => b.addEventListener("click", () => theme(b.dataset.themeChoice)));
 document.getElementById("darkTheme")?.addEventListener("click", () => theme("dark"));
 document.getElementById("lightTheme")?.addEventListener("click", () => theme("light"));
 theme(html.dataset.theme === "light" ? "light" : "dark");
 window.addEventListener("storage",e => { if (e.key === "magic-theme-ref2") theme(e.newValue === "light" ? "light" : "dark"); });
 const profile = document.getElementById("profileDialog");
 document.querySelectorAll("[data-open-profile]").forEach(b => b.addEventListener("click", () => { closeDrawer(); profile?.showModal(); }));
 document.querySelector("[data-close-profile]")?.addEventListener("click", () => profile.close());
 profile?.addEventListener("click",e => {
   if (e.target !== profile) return;
   const r=profile.getBoundingClientRect();
   if (e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) profile.close();
 });
 const messageInput = document.getElementById("messageInput");
 document.querySelectorAll("[data-focus-input]").forEach(b => b.addEventListener("click",() => { closeDrawer(); messageInput?.focus(); }));
 document.querySelectorAll("[data-prompt]").forEach(b => b.addEventListener("click", () => {
   if (typeof isLoading !== "undefined" && isLoading) return;
   closeDrawer(false);
   const search=document.getElementById("chatSearch");
   if (search) { search.value=""; filterChat(); }
   if (typeof setMode === "function" && typeof sendMessage === "function") { setMode("ai"); sendMessage(b.dataset.prompt); }
 }));
 document.querySelectorAll("[data-human-mode]").forEach(b => b.addEventListener("click", () => {
   if (typeof isLoading !== "undefined" && isLoading) return;
   closeDrawer(false);
   if (typeof setMode === "function") setMode("human");
 }));
 document.getElementById("threadsBack")?.addEventListener("click",() => { body.classList.remove("thread-open"); document.querySelector(".thread.selected")?.focus(); });
 const search=document.getElementById("chatSearch");
 function filterChat() {
   if (!search) return;
   const value=search.value.trim().toLocaleLowerCase("ru");
   const welcome=document.getElementById("welcome"), chat=document.getElementById("chatView");
   let elements=[];
   if (chat && !chat.hidden) elements=[...chat.querySelectorAll(".message")];
   else if (welcome && welcome.dataset.mode !== "human") elements=[...welcome.querySelectorAll(".reference-directory li")];
   let found=0;
   for (const el of elements) {
     const hit=!value || el.textContent.toLocaleLowerCase("ru").includes(value);
     el.hidden=!hit;
     if (hit) found++;
   }
   const status=document.getElementById("searchStatus");
   const empty=document.getElementById("searchEmpty");
   if (status) status.textContent=value ? "Найдено: "+found : "";
   if (empty) empty.hidden=!value || found>0;
 }
 search?.addEventListener("input",filterChat);
 search?.addEventListener("keydown",e => { if (e.key==="Escape") { search.value="";filterChat();search.blur(); } });
 if (search) {
   const messages=document.getElementById("messages");
   if (messages) new MutationObserver(filterChat).observe(messages,{childList:true});
   const welcome=document.getElementById("welcome"),chat=document.getElementById("chatView");
   [welcome,chat].filter(Boolean).forEach(el => new MutationObserver(filterChat).observe(el,{attributes:true,attributeFilter:["hidden","data-mode"]}));
 }
 if (mobile() && document.activeElement === messageInput) messageInput?.blur();
})();
