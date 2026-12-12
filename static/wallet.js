/* A real three-slot deck. The selected card swaps slots with the front card. */
(() => {
 "use strict";
 const deck=document.getElementById("walletDeck");
 if(!deck) return;
 const cards=[...deck.querySelectorAll("[data-wallet-card]")];
 const byKey=new Map(cards.map(card=>[card.dataset.walletCard,card]));
 const status=document.getElementById("walletStatus");
 const labels={pass:"Пропуск в кампус",library:"Библиотечная карта",student:"Студенческий билет"};
 const initialOrder=["pass","library","student"];
 let order=[...initialOrder];
 let hoverLockedUntil=0;
 let hoverAnchor=null;
 let lastPointer=null;
 const now=()=>performance.now();
 function render(announce=true) {
   order.forEach((key,slot)=>{
     const card=byKey.get(key);
     card.dataset.slot=String(slot);
     card.setAttribute("aria-pressed",String(slot===2));
     const content=card.querySelector(".wallet-card-content");
     if(content) content.setAttribute("aria-hidden",String(slot!==2));
   });
   const key=order[2];
   deck.dataset.activeCard=key;
   if(status && announce) status.textContent=labels[key]+(deck.dataset.profileSaved==="true"?". Данные твоего профиля.":". Личные данные пока не заполнены.");
 }
 function selectCard(key,point=null) {
   const slot=order.indexOf(key);
   if(slot<0 || slot===2) return;
   [order[slot],order[2]]=[order[2],order[slot]];
   hoverLockedUntil=now()+460;
   hoverAnchor=point || lastPointer;
   render();
 }
 for(const card of cards) {
   const key=card.dataset.walletCard;
   card.addEventListener("focus",()=>selectCard(key));
   card.addEventListener("click",()=>selectCard(key));
   card.addEventListener("keydown",event=>{
     if(event.key==="Escape") {
       event.preventDefault();
       order=[...initialOrder];hoverLockedUntil=now()+460;
       render();
       return;
     }
     if(event.key==="Enter" || event.key===" ") {
       event.preventDefault();selectCard(key);return;
     }
     const step=["ArrowRight","ArrowDown"].includes(event.key)?1:["ArrowLeft","ArrowUp"].includes(event.key)?-1:0;
     if(!step) return;
     event.preventDefault();
     const slot=order.indexOf(key);
     byKey.get(order[(slot+step+3)%3]).focus();
   });
 }
 deck.addEventListener("pointermove",event=>{
   if(event.pointerType==="touch") return;
   const point={x:event.clientX,y:event.clientY};
   const moved=!lastPointer || point.x!==lastPointer.x || point.y!==lastPointer.y;
   lastPointer=point;
   if(!moved || now()<hoverLockedUntil) return;
   if(hoverAnchor && Math.hypot(point.x-hoverAnchor.x,point.y-hoverAnchor.y)<10) return;
   const card=event.target.closest("[data-wallet-card]");
   if(card && deck.contains(card)) selectCard(card.dataset.walletCard,point);
 });
 // Reordering itself must never trigger another selection under a stationary cursor.
 deck.addEventListener("pointerleave",()=>{
   lastPointer=null;
   hoverAnchor=null;
 });
 render(false);
})();
