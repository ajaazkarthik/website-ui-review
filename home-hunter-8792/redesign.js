/* Scrollspy for property page section jump pills */
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.pside .jump a[href^="#"]'));
  if (!links.length || !('IntersectionObserver' in window)) return;
  var byId = {};
  var targets = [];
  links.forEach(function (a) {
    var id = a.getAttribute('href').slice(1);
    var el = document.getElementById(id);
    if (el) {
      byId[id] = a;
      targets.push(el);
    }
  });
  if (!targets.length) return;
  var activeId = '';
  function setOn(id) {
    if (!id || id === activeId) return;
    activeId = id;
    links.forEach(function (a) {
      a.classList.toggle('on', a === byId[id]);
    });
  }
  var visible = new Set();
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (e.isIntersecting) visible.add(e.target.id);
      else visible.delete(e.target.id);
    });
    for (var i = 0; i < targets.length; i++) {
      if (visible.has(targets[i].id)) {
        setOn(targets[i].id);
        return;
      }
    }
  }, { rootMargin: '-88px 0px -55% 0px', threshold: 0 });
  targets.forEach(function (el) { io.observe(el); });
})();
