(function(){
  var root=document.documentElement,saved=localStorage.getItem('theme');
  if(!saved){saved=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}
  root.setAttribute('data-theme',saved);
  window.toggleTheme=function(){var n=root.getAttribute('data-theme')==='dark'?'light':'dark';root.setAttribute('data-theme',n);localStorage.setItem('theme',n)};
  window.toggleMenu=function(){document.querySelector('.side').classList.toggle('open')};
  document.addEventListener('DOMContentLoaded',function(){
    var box=document.getElementById('toasts');
    document.querySelectorAll('[data-toast]').forEach(function(el){
      var d=document.createElement('div');d.className='toast '+(el.dataset.kind==='err'?'err':'');d.textContent=el.dataset.toast;box.appendChild(d);
      setTimeout(function(){d.remove()},5000)});
    // tasdiqlash oynasi (modal)
    var bg=document.getElementById('confirm'),pending=null;
    document.addEventListener('submit',function(e){
      var f=e.target,msg=f.getAttribute('data-confirm');
      if(msg&&!f._ok){e.preventDefault();pending=f;document.getElementById('confirm-text').textContent=msg;bg.classList.add('show');return}
      f.querySelectorAll('button[type=submit],button:not([type])').forEach(function(b){b.disabled=true;b.dataset.t=b.textContent;b.textContent='⏳ Yuklanmoqda...'});
    });
    document.getElementById('confirm-yes').onclick=function(){bg.classList.remove('show');if(pending){pending._ok=true;pending.requestSubmit()}};
    document.getElementById('confirm-no').onclick=function(){bg.classList.remove('show');pending=null};
    var all=document.getElementById('select-all');
    if(all){all.onchange=function(){document.querySelectorAll('input[name=ids]').forEach(function(c){c.checked=all.checked})}}
  });
})();
