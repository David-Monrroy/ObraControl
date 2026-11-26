(() => {
  const dialog = document.getElementById('delete-dialog');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  const form = dialog.querySelector('[data-delete-form]');
  let trigger = null;
  let loading = false;
  document.addEventListener('click', async event => {
    const link = event.target.closest('a[data-delete-confirm]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (loading || dialog.open) return;
    loading = true;
    link.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(link.href, {headers: {Accept: 'application/json'}, credentials: 'same-origin'});
      if (!response.ok) throw new Error('No se pudo abrir la confirmación.');
      const data = await response.json();
      dialog.querySelector('#delete-dialog-title').textContent = data.delete_title;
      dialog.querySelector('[data-delete-name]').textContent = data.record_name;
      dialog.querySelector('[data-delete-description]').textContent = data.description;
      const impact = dialog.querySelector('[data-delete-impact]');
      impact.replaceChildren();
      for (const item of data.impact) {
        const row = document.createElement('li');
        const label = document.createElement('span'); label.textContent = item.label;
        const count = document.createElement('strong'); count.textContent = item.count;
        row.append(label, count); impact.appendChild(row);
      }
      form.action = link.href;
      form.querySelector('button[type="submit"]').disabled = false;
      trigger = link;
      dialog.showModal();
      dialog.querySelector('[data-delete-cancel][autofocus]').focus();
    } catch {
      window.location.assign(link.href);
    } finally {
      loading = false;
      link.removeAttribute('aria-busy');
    }
  });
  dialog.querySelectorAll('[data-delete-cancel]').forEach(button => {
    button.addEventListener('click', () => dialog.close());
  });
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => {if (trigger?.isConnected) trigger.focus();});
  form.addEventListener('submit', () => {form.querySelector('button[type="submit"]').disabled = true;});
})();
