/* 법안 상태 칸을 조기경보의 법안 상태 정본에서 읽어 채운다. <span data-bill-live="s6088">적어 둔 상태</span>. 못 읽으면 적어 둔 글이 그대로 남는다. data-bill-was="presented"를 함께 적으면 단계가 달라졌을 때 해설이 그 전 것임을 덧붙인다. (정본 US_Congress/site_common/bill-live.js) */
(function () {
  var els = [].slice.call(document.querySelectorAll('[data-bill-live]'));
  if (!els.length || !window.fetch) return;
  function md(s, y) { var p = s.split('-'); return (p[0] === y ? '' : p[0] + '년 ') + (+p[1]) + '월 ' + (+p[2]) + '일'; }
  fetch('https://us-congress-watch.github.io/early-warning/bill_status.json', { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (d) {
    var y = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' }).slice(0, 4);
    els.forEach(function (el) {
      var b = d.bills[el.dataset.billLive];
      if (!b) return;
      var over = b.code === 'presented' && b.decide_by && Date.parse(b.checked) - Date.parse(b.decide_by) >= 2 * 864e5;   // 한국 아침은 미국 전날이라 하루 더 기다린다
      el.textContent = b.status_ko + (b.vote ? ' ' + b.vote : '') + (b.law ? ' P.L. ' + b.law : '') + ' (미국 ' + md(b.date, y) + ', ' + md(b.checked, y) + ' 확인' +
        (b.check === 'ok' ? '' : ', 그 뒤 확인 실패') + (over ? ', 서명 기한 ' + md(b.decide_by, y) + '이 지났으나 결과 기록은 아직 없음' : '') + ')';
      if (el.dataset.billWas && b.code !== el.dataset.billWas) el.textContent += '. 이 쪽의 다른 설명은 이 결과가 나오기 전에 쓴 것';
    });
  }).catch(function () {});
})();
