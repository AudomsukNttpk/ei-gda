// Individual Test upload form: the server needs classification_acknowledged to equal the chosen level.
(function () {
  const form = document.getElementById('individualForm');
  if (!form) return;
  const ack = document.getElementById('itAck'), box = document.getElementById('itAckBox'), text = document.getElementById('itAckText');
  const files = document.getElementById('itFiles'), list = document.getElementById('itFileList');
  const WORDS = {
    open: 'รับทราบว่าเอกสารจะถูกส่งให้ Google Gemini (นอกองค์กร) เพื่อประเมิน',
    confidential: 'รับทราบว่าเอกสารจะถูกประเมินด้วยโมเดลภายในองค์กรเท่านั้น',
  };
  const level = () => (form.querySelector('[name="data_classification"]:checked') || {}).value || '';
  const sync = () => { ack.value = box.checked ? level() : ''; };
  form.querySelectorAll('[name="data_classification"]').forEach(r => r.addEventListener('change', () => {
    text.textContent = WORDS[level()]; box.checked = false; sync();
  }));
  box.addEventListener('change', sync);
  files.addEventListener('change', () => {
    list.replaceChildren(...[...files.files].map(f => Object.assign(document.createElement('li'), { textContent: f.name })));
  });
  form.addEventListener('submit', sync);
})();
