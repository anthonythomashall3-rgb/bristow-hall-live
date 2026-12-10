/* THE PHONE LAYER, the part that needs a script (9 Dec 2026; see ops/site/mobile.css). At 760px and narrower: the Menu button, the
   "swipe sideways" note over a table or chart that is wider than the screen, and the labels of the data tables' cards. It reads and
   changes no figure. If it fails, the pages stand as they were. */
(function(){
  'use strict';
  var mq=window.matchMedia('(max-width:760px)');
  function menu(){
    var row=document.querySelector('.bh .bhrow'),nav=row&&row.querySelector('.nav');
    if(!row||!nav||row.querySelector('.mnav-btn'))return;
    if(!nav.id)nav.id='mnav';
    var b=document.createElement('button');b.type='button';b.className='mnav-btn';b.setAttribute('aria-controls',nav.id);b.setAttribute('aria-expanded','false');b.setAttribute('aria-label','Menu');
    b.innerHTML='<i aria-hidden="true"></i><span>Menu</span>';
    b.addEventListener('click',function(){var o=!nav.classList.contains('open');nav.classList.toggle('open',o);b.setAttribute('aria-expanded',o?'true':'false');});
    nav.addEventListener('click',function(e){if(e.target&&e.target.tagName==='A'){nav.classList.remove('open');b.setAttribute('aria-expanded','false');}});
    row.insertBefore(b,nav);
  }
  function cards(){
    Array.prototype.forEach.call(document.querySelectorAll('table.dtab'),function(t){
      var hs=t.tHead&&t.tHead.rows[0]?t.tHead.rows[0].cells:null;if(!hs||!t.tBodies[0])return;
      var shown=[],lab=[];
      for(var i=0;i<hs.length;i++){shown.push(t.classList.contains('mcards')?hs[i].getAttribute('data-mshown')==='1':(hs[i].offsetWidth>0&&getComputedStyle(hs[i]).display!=='none'));hs[i].setAttribute('data-mshown',shown[i]?'1':'0');lab.push((hs[i].textContent||'').replace(/[▲▼]/g,'').trim());}
      var si=lab.indexOf('Series');if(si<0)si=0;var ti=lab.indexOf('Tool');
      Array.prototype.forEach.call(t.tBodies[0].rows,function(r){
        if(r.cells.length!==hs.length){Array.prototype.forEach.call(r.cells,function(c){c.setAttribute('data-l','');});return;}
        for(var i=0;i<r.cells.length;i++){var c=r.cells[i];
          if(!shown[i]){c.removeAttribute('data-l');continue;}
          if(i===ti){c.classList.add('mtool');c.setAttribute('data-l','');continue;}
          c.setAttribute('data-l',i===si?'':lab[i]);
          c.classList.toggle('mempty',!(c.textContent||'').trim());
          c.classList.toggle('mwrap',i!==si&&(c.textContent||'').trim().length>44);}
      });
      t.classList.add('mcards');
    });
  }
  function hints(){
    var done=[];
    Array.prototype.forEach.call(document.querySelectorAll('table'),function(t){
      if(t.classList.contains('dtab')||!t.offsetWidth)return;
      var s=t,p=t.parentElement;
      if(getComputedStyle(t).display==='block'&&/auto|scroll/.test(getComputedStyle(t).overflowX)){s=t;}
      else if(p&&/auto|scroll/.test(getComputedStyle(p).overflowX)){s=p;}
      else if(p&&t.scrollWidth>p.clientWidth+4){var w=document.createElement('div');w.className='mscroll';p.insertBefore(w,t);w.appendChild(t);s=w;}
      else return;
      done.push([s,'table']);
    });
    Array.prototype.forEach.call(document.querySelectorAll('#sp-peak,#sp-trough'),function(s){done.push([s,'chart',0]);});
    Array.prototype.forEach.call(document.querySelectorAll('.chartscroll,.fc #chart'),function(s){done.push([s,'chart',1]);});   // a chart over time opens at its latest months
    done.forEach(function(d){
      var s=d[0],h=s.previousElementSibling,wide=s.scrollWidth>s.clientWidth+4;
      if(!h||!h.classList||!h.classList.contains('mhint')){h=document.createElement('div');h.className='mhint';h.setAttribute('aria-hidden','true');h.textContent='↔ Swipe the '+d[1]+' sideways to see all of it';s.parentNode.insertBefore(h,s);
        s.addEventListener('touchmove',function(){h.classList.add('gone');s.setAttribute('data-mused','1');},{passive:true});}
      if(d[2]&&wide&&!s.getAttribute('data-mend')){s.scrollLeft=s.scrollWidth;s.setAttribute('data-mend','1');}
      if(!wide)h.classList.add('gone');else if(!s.getAttribute('data-mused'))h.classList.remove('gone');
    });
  }
  function slider(){var s=document.getElementById('slider');if(s&&s.tagName.toLowerCase()==='svg')s.setAttribute('preserveAspectRatio',mq.matches?'none':'xMidYMid meet');}
  function run(){try{menu();}catch(e){}
    if(mq.matches){try{cards();}catch(e){}try{hints();}catch(e){}}
    try{slider();}catch(e){}}
  var tm=null;function later(){clearTimeout(tm);tm=setTimeout(run,150);}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',run);else run();
  window.addEventListener('load',function(){run();setTimeout(run,1200);setTimeout(run,4000);});
  window.addEventListener('resize',later);
  if(mq.addEventListener)mq.addEventListener('change',later);
  try{new MutationObserver(function(m){for(var i=0;i<m.length;i++){var n=m[i].target;if(n&&n.nodeType===1&&(n.tagName==='TBODY'||n.tagName==='TABLE')){later();return;}}}).observe(document.body,{childList:true,subtree:true});}catch(e){}
})();
