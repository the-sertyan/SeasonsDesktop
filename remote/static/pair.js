'use strict';
(async () => {
  const msg = document.getElementById('msg'), ic = document.getElementById('ic'), retry = document.getElementById('retry');
  const fail = (t, e = '⚠️') => { ic.textContent = e; msg.textContent = t; retry.classList.remove('hidden'); };
  const token = new URLSearchParams(location.search).get('token');
  if (!token) return fail('В ссылке нет токена. Отсканируйте QR-код в приложении заново.');
  try {
    const r = await fetch('/api/pair/confirm', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                  body: JSON.stringify({ token }) });
    const j = await r.json().catch(() => ({}));
    if (r.ok && j.token) {
      localStorage.setItem('sd_token', j.token);
      history.replaceState(null, '', '/pair');           // убираем одноразовый токен из адресной строки
      ic.textContent = '✅';
      msg.textContent = 'Готово! Открываю пульт…';
      setTimeout(() => location.replace('/'), 500);
    } else if (r.status === 429) fail('Слишком много попыток. Подождите минуту и повторите.', '⏳');
    else if (r.status === 410) fail('QR-код устарел или уже использован. В приложении нажмите «Обновить QR» и отсканируйте заново.', '⌛');
    else fail('Неверный токен. Отсканируйте QR-код в приложении заново.');
  } catch (e) {
    fail('Не удалось связаться с компьютером. Телефон должен быть в той же Wi-Fi, что и ПК.', '📡');
  }
})();
