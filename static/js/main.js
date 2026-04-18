const TK='mr-lms-theme';
function applyTheme(t){document.documentElement.setAttribute('data-theme',t);localStorage.setItem(TK,t);document.querySelectorAll('.theme-icon').forEach(e=>e.textContent=t==='dark'?'☀️':'🌙');document.querySelectorAll('.theme-label').forEach(e=>e.textContent=t==='dark'?'Light':'Dark');}
function toggleTheme(){applyTheme(document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark');}
(function(){applyTheme(localStorage.getItem(TK)||'light');})();
function toggleSidebar(){const s=document.getElementById('sidebar'),o=document.getElementById('sidebarOverlay');if(s){s.classList.toggle('open');if(o)o.classList.toggle('show');}}
function openModal(id){document.getElementById(id)?.classList.remove('hidden');}
function closeModal(id){document.getElementById(id)?.classList.add('hidden');}
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.querySelectorAll('.modal-overlay:not(.hidden)').forEach(m=>m.classList.add('hidden'));});
document.addEventListener('DOMContentLoaded',()=>{
  setTimeout(()=>{document.querySelectorAll('.flash').forEach(el=>{el.style.transition='opacity .5s,transform .5s';el.style.opacity='0';el.style.transform='translateX(12px)';setTimeout(()=>el.remove(),500);});},4500);
  document.querySelectorAll('form[data-confirm]').forEach(f=>f.addEventListener('submit',e=>{if(!confirm(f.dataset.confirm))e.preventDefault();}));
  document.querySelectorAll('.stat-number[data-count]').forEach(el=>{const t=parseInt(el.dataset.count);let c=0;const s=Math.max(1,Math.ceil(t/40));const iv=setInterval(()=>{c=Math.min(c+s,t);el.textContent=c;if(c>=t)clearInterval(iv);},25);});
  document.querySelectorAll('.progress-fill[data-pct]').forEach(el=>{const p=el.dataset.pct;el.style.width='0%';requestAnimationFrame(()=>setTimeout(()=>{el.style.width=p+'%';},100));});
  const timerEl=document.getElementById('quizTimer');
  if(timerEl){let secs=parseInt(timerEl.dataset.secs);if(secs>0){const iv=setInterval(()=>{secs--;const m=String(Math.floor(secs/60)).padStart(2,'0');const s=String(secs%60).padStart(2,'0');timerEl.textContent=m+':'+s;if(secs<=60)timerEl.style.color='var(--danger)';if(secs<=0){clearInterval(iv);document.getElementById('examForm')?.submit();}},1000);}}
});
