(() => {
  const form = document.querySelector('[data-estimate-form]');
  if (!form) return;
  const parse = id => JSON.parse(document.getElementById(id)?.textContent || 'null');
  const surfaces = parse('surfaces-data') || [], activities = parse('activities-data') || [], materials = parse('materials-data') || [];
  const saved = parse('saved-measurement-data');
  const existingKind = parse('existing-kind-data'), estimateState = parse('estimate-state-data');
  const field = name => form.querySelector(`[name="estimate-${name}"], [name="${name}"], [name="material-${name}"]`);
  const numeric = element => element?.value?.trim() ? Number(element.value.trim().replace(',', '.')) : NaN;
  const format = value => new Intl.NumberFormat('es-CO', {maximumFractionDigits: 3, useGrouping: false}).format(value);
  const rounded = value => Math.round((value + Number.EPSILON) * 1000) / 1000;
  // Material quantities show two decimals (three for m, m² and m³), without rounding.
  const quantityText = (value, unit) => format(['m', 'm²', 'm³', 'm2', 'm3'].includes(String(unit).trim().toLowerCase())
    ? value : Math.trunc(Math.round(value * 1000) / 10) / 100);
  const write = (selector, value) => document.querySelectorAll(selector).forEach(item => {item.textContent = value;});
  const choices = [...form.querySelectorAll('[data-surface-choice]')];
  const available = row => surfaces.find(item => String(item.id) === row.querySelector('input').value);

  function update() {
    const spaceId = field('space').value;
    let shown = 0;
    choices.forEach(row => {
      const surface = available(row), checkbox = row.querySelector('input');
      const sameSpace = surface && String(surface.space_id) === spaceId;
      row.hidden = !sameSpace;
      if (sameSpace) shown++;
      const unavailable = !sameSpace || surface?.needs_review;
      if (!saved) {
        checkbox.disabled = Boolean(unavailable);
        if (unavailable) checkbox.checked = false;
      }
      row.querySelector('[data-choice-name]').textContent = surface?.name || '';
      row.querySelector('[data-choice-quantity]').textContent = surface?.needs_review ? 'Revisar medidas antes de estimar'
        : `${surface?.type_label || ''} · ${format(Number(surface?.quantity))} ${surface?.unit || ''}`;
    });
    // Normalize restored or submitted checkboxes before calculating and locking
    // the other choices. The selected checkbox stays enabled so it can be cleared.
    const selectedChoice = choices.find(row => row.querySelector('input').checked);
    choices.forEach(row => {
      const checkbox = row.querySelector('input');
      if (!saved) {
        if (row !== selectedChoice) checkbox.checked = false;
        checkbox.disabled = checkbox.disabled || Boolean(selectedChoice && row !== selectedChoice);
      }
      row.classList.toggle('unavailable', checkbox.disabled);
    });
    const selected = choices.filter(row => row.querySelector('input').checked).map(available).filter(Boolean);
    const compatible = selected.length ? activities.filter(item =>
      (selected.every(surface => item.types.includes(surface.type) &&
        (item.kind && item.kind !== 'generic'
          ? item.kind === 'vinyl' ? surface.type === 'floor' && surface.unit === 'm²'
            : item.kind === 'drywall' ? surface.type === 'ceiling' && surface.unit === 'm²'
            : surface.type === 'wall' && (surface.unit === 'm²' || item.kind === 'baseboard' && surface.unit === 'm')
          : item.unit === surface.unit)) &&
        (existingKind !== 'generic' || !item.kind || item.kind === 'generic' || item.id === estimateState?.activity_id)) ||
      estimateState && item.id === estimateState.activity_id && (saved || existingKind !== 'generic')) : [];
    const activityField = field('activity');
    const previousActivity = activityField.value;
    const placeholder = !selected.length ? 'Selecciona una superficie primero' : !compatible.length ? 'No hay actividades compatibles' : 'Selecciona una actividad';
    const signature = `${placeholder}|${compatible.map(item => item.id).join(',')}`;
    if (activityField.dataset.optionsSignature !== signature) {
      activityField.replaceChildren(new Option(placeholder, ''));
      compatible.forEach(item => activityField.add(new Option(item.name, String(item.id))));
      activityField.value = compatible.some(item => String(item.id) === previousActivity) ? previousActivity : '';
      activityField.dataset.optionsSignature = signature;
    }
    const selectedSurface = selected.map(item => item.id).join(',');
    if (!estimateState && selected.length === 1 && selected[0].type === 'ceiling' &&
        (activityField.dataset.selectedSurface !== selectedSurface || !activityField.value)) {
      const automatic = compatible.find(item => item.kind === 'drywall');
      if (automatic) activityField.value = String(automatic.id);
    }
    activityField.dataset.selectedSurface = selectedSurface;
    activityField.disabled = !selected.length || !compatible.length || Boolean(existingKind && existingKind !== 'generic') || Boolean(estimateState?.lock_activity);
    const activity = compatible.find(item => String(item.id) === activityField.value);
    const kind = activity ? (existingKind || activity.kind || 'generic') : 'generic';
    const finishing = window.wallFinishing?.update({selected, activity, kind, saved, completed: estimateState?.completed});
    const material = materials.find(item => item.id === activity?.material_id);
    const materialField = field('material');
    if (materialField) { materialField.value = material ? String(material.id) : ''; materialField.disabled = true; }
    const assignedInput = form.querySelector('[data-assigned-material]');
    if (assignedInput) assignedInput.value = material ? `${material.name} (${material.unit})` : activity ? 'Material no configurado' : 'Selecciona una actividad';
    const activityMessage = !selected.length ? 'Primero selecciona una superficie.'
      : !compatible.length ? 'No hay actividades configuradas para esta superficie. Solicita al responsable que configure la actividad.'
      : 'Estas actividades son compatibles con la superficie seleccionada.';
    write('[data-activity-message]', activityMessage);
    const unit = finishing?.unit || saved?.unit || selected[0]?.unit || '';
    const consistent = selected.length > 0 && selected.every(item => item.unit === unit && !item.needs_review);
    const quantity = finishing?.quantity ?? (saved ? Number(saved.quantity) : rounded(selected.reduce((sum, item) => sum + Number(item.quantity), 0)));
    // Plaster areas keep up to eight decimals internally; show three without rounding.
    const workFormat = kind === 'plaster' ? value => format(Math.floor(value * 1000 + 1e-6) / 1000) : format;
    const valid = finishing ? finishing.workValid : Boolean(saved) || consistent;
    const editLink = form.querySelector('[data-edit-space]');
    editLink.hidden = !spaceId;
    if (spaceId) editLink.href = `/espacios/${encodeURIComponent(spaceId)}/`;
    write('[data-estimate-gross]', saved ? 'Historial guardado' : consistent ? `${format(selected.reduce((sum, item) => sum + Number(item.gross), 0))} ${unit}` : '—');
    write('[data-estimate-deducted]', saved ? 'Incluidos en el cálculo' : consistent && unit === 'm²' ? `${format(selected.reduce((sum, item) => sum + Number(item.deducted), 0))} m²` : 'No aplica');
    write('[data-estimate-net], #preview-quantity, #mobile-preview-quantity', valid ? `${workFormat(quantity)} ${unit}` : '—');
    if (finishing && kind === 'baseboard') {
      write('[data-estimate-gross]', `${format(finishing.gross)} m`);
      write('[data-estimate-deducted]', `${format(finishing.gross - finishing.quantity)} m`);
    }
    write('[data-picker-message]', !spaceId ? 'Selecciona un espacio para ver sus superficies.' : !shown ? 'Este espacio aún no tiene superficies. Agrégalas desde el detalle del espacio.' : selected.length ? 'Para elegir otra superficie, desmarca la actual o pulsa «Limpiar».' : 'Selecciona una superficie. Las mediciones pendientes de revisión deben guardarse antes.');
    const message = saved ? 'La estimación terminada conserva su cantidad guardada.' : selected.length ? 'Una superficie seleccionada. Se guardará su estimación individual.' : 'Selecciona una superficie.';
    write('[data-estimate-measurement-message], #preview-formula', message);
    const rate = numeric(field('rate')), coats = numeric(field('coats')), waste = numeric(field('waste_percent'));
    const amountValid = valid && activity && material && rate > 0 && coats >= 1 && waste >= 0 && waste <= 100;
    const materialFields = form.querySelector('[data-material-fields]');
    if (materialFields) {
      materialFields.disabled = !valid || !activity || Boolean(finishing);
      materialFields.hidden = Boolean(finishing);
    }
    let totalMaterial = 0;
    const preview = form.querySelector('[data-individual-preview]');
    preview.replaceChildren();
    selected.forEach(surface => {
      const work = finishing?.rows.find(row => row.id === surface.id);
      const q = work?.quantity ?? (saved ? Number(saved.quantity) : Number(surface.quantity));
      const base = field('rate_mode')?.value === 'coverage' ? q * coats / rate : q * coats * rate;
      const amount = rounded(base * (1 + waste / 100));
      if (amountValid) totalMaterial += amount;
      const row = document.createElement('div'); row.className = 'individual-preview-row';
      for (const text of [surface.name, `${workFormat(q)} ${unit}`, finishing ? '' : amountValid ? `${quantityText(amount, material.unit)} ${material.unit}` : '']) {
        const cell = document.createElement('span'); cell.textContent = text; row.appendChild(cell);
      }
      preview.appendChild(row);
    });
    write('#preview-material, #mobile-preview-material', finishing ? (finishing.valid ? finishing.totalText || `${quantityText(finishing.total, finishing.materialUnit)} ${finishing.materialUnit}` : '—') : amountValid ? `${quantityText(rounded(totalMaterial), material.unit)} ${material.unit}` : '—');
    form.querySelector('button[type="submit"]').disabled = !valid || !activity || (finishing ? !finishing.valid : activity.unit !== unit || Boolean(materialFields) && !material);
  }
  form.querySelector('[data-clear-surfaces]').addEventListener('click', () => {
    if (!saved) choices.forEach(row => {row.querySelector('input').checked = false;});
    update();
  });
  form.addEventListener('change', update);
  form.addEventListener('input', update);
  // Chrome can restore checked surfaces after deferred scripts have initialized.
  window.addEventListener('pageshow', () => requestAnimationFrame(update));
  form.addEventListener('reset', () => requestAnimationFrame(update));
  update();
})();
