// product-visuals v1: mini tours ([data-pv-tour]) and enlargeable screenshots ([data-pv-zoom], or every <img> inside
// [data-pv-zoom-all]). Edit in replypen/replypen-skills (skills/product-visuals/assets/pv.js); sites copy it unchanged.
// External file, no dependencies, no inline styles: safe under `script-src 'self'`.
(function () {
  if (window.pvLoaded) return; // a page that includes the file twice still binds once
  window.pvLoaded = true;
  function fit(root) { // data-pv-width: lay the mock out at that width and zoom it to the stage (pv.css)
    var w = parseInt(root.getAttribute('data-pv-width'), 10), stage = root.querySelector('.pv-stage');
    if (!w || !stage || !window.ResizeObserver) return;
    var last = 0;
    function update() { // only on a width change: the zoom changes the stage's height, which would re-fire the observer
      var cw = stage.clientWidth;
      if (cw && cw !== last) { last = cw; root.style.setProperty('--pv-zoom', String(cw / w)); }
    }
    root.style.setProperty('--pv-w', w + 'px');
    root.setAttribute('data-pv-fit', '');
    update();
    new ResizeObserver(function () { requestAnimationFrame(update); }).observe(stage);
  }
  function tour(root) {
    fit(root);
    var steps = root.querySelectorAll('.pv-steps > li');
    var n = steps.length;
    if (!n) return;
    var stage = root.querySelector('.pv-stage');
    if (stage) { stage.setAttribute('inert', ''); stage.setAttribute('aria-hidden', 'true'); }
    var nav = document.createElement('div');
    nav.className = 'pv-nav';
    nav.innerHTML = '<span class="pv-count"></span><span class="pv-live" aria-live="polite"></span>' +
      '<button type="button" data-pv-prev>Back</button><button type="button" data-pv-next>Next</button>';
    root.appendChild(nav);
    var count = nav.querySelector('.pv-count'), live = nav.querySelector('.pv-live'), prev = nav.querySelector('[data-pv-prev]'), next = nav.querySelector('[data-pv-next]');
    var cur = Math.min(Math.max(parseInt(root.getAttribute('data-cur'), 10) || 1, 1), n);
    function go(i) {
      cur = i;
      root.setAttribute('data-cur', String(i));
      steps.forEach(function (li, k) { if (k === i - 1) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current'); });
      count.textContent = 'Step ' + i + ' of ' + n;
      if (announce) live.textContent = count.textContent + '. ' + steps[i - 1].textContent.trim();
      prev.setAttribute('aria-disabled', String(i === 1));
      next.setAttribute('aria-disabled', 'false');
      next.textContent = i === n ? 'Start over' : 'Next';
    }
    var announce = false; // silent on load; every Back/Next reads the new step aloud
    prev.addEventListener('click', function () { announce = true; if (cur > 1) go(cur - 1); });
    next.addEventListener('click', function () { announce = true; go(cur === n ? 1 : cur + 1); });
    root.setAttribute('data-pv-ready', '');
    go(cur);
  }

  var dialog;
  function zoom(a) {
    a.addEventListener('click', function (e) {
      if (!window.HTMLDialogElement || e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      if (!dialog) {
        dialog = document.createElement('dialog');
        dialog.className = 'pv-dialog';
        dialog.innerHTML = '<button type="button" class="pv-dialog-close" aria-label="Close">×</button><img alt="">';
        dialog.addEventListener('click', function (ev) { if (ev.target === dialog || ev.target.tagName === 'IMG' || ev.target.classList.contains('pv-dialog-close')) dialog.close(); });
        document.body.appendChild(dialog);
      }
      var thumb = a.querySelector('img'), img = dialog.querySelector('img');
      img.src = a.getAttribute('href');
      img.alt = thumb ? thumb.alt : '';
      dialog.setAttribute('aria-label', a.getAttribute('aria-label') || img.alt || 'Enlarged image');
      dialog.showModal();
      dialog.querySelector('.pv-dialog-close').focus();
      dialog.addEventListener('close', function () { a.focus(); }, { once: true });
    });
  }

  function init() {
    document.querySelectorAll('[data-pv-tour]').forEach(tour);
    document.querySelectorAll('[data-pv-zoom-all] img').forEach(function (img) {
      if (img.closest('a, [data-pv-tour]')) return;
      var a = document.createElement('a');
      a.href = img.currentSrc || img.src;
      a.setAttribute('data-pv-zoom', '');
      a.setAttribute('aria-label', 'Enlarge image: ' + (img.alt || 'screenshot'));
      img.parentNode.insertBefore(a, img);
      a.appendChild(img);
    });
    document.querySelectorAll('[data-pv-zoom]').forEach(zoom);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
