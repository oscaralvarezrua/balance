/* Finanzas — interfaz. Sin dependencias salvo charts.js (gráficos SVG). */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const MONEDA = document.body.dataset.moneda || 'EUR';
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const MES_C = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  const nfMoney = new Intl.NumberFormat('es-ES', { style: 'currency', currency: MONEDA, useGrouping: 'always' });
  const nfMoney0 = new Intl.NumberFormat('es-ES', { style: 'currency', currency: MONEDA, maximumFractionDigits: 0, useGrouping: 'always' });
  const nfPct = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 0 });

  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const money = (v) => nfMoney.format(v || 0);
  const signed = (v, tipo) => (tipo === 'ingreso' || (tipo == null && v > 0) ? '+' : v < 0 || tipo === 'gasto' ? '−' : '') + nfMoney.format(Math.abs(v));
  // importe grande con los céntimos más pequeños y en gris
  const moneyHTML = (v) => {
    const parts = nfMoney.formatToParts(v || 0);
    const i = parts.findIndex((p) => p.type === 'decimal');
    if (i < 0) return esc(nfMoney.format(v || 0));
    const a = parts.slice(0, i).map((p) => p.value).join('');
    const b = parts.slice(i).map((p) => p.value).join('');
    return `${esc(a)}<span class="cents">${esc(b)}</span>`;
  };
  const fechaCorta = (iso) => { const [y, m, d] = iso.split('-').map(Number); return `${d} ${MES_C[m - 1]}${y !== new Date().getFullYear() ? ' ' + y : ''}`; };
  const hoyISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
  const inicial = (n) => { const w = String(n || '?').trim().split(/\s+/); return (w[0][0] + (w[1] && w[1].length > 2 ? w[1][0] : '')).toUpperCase(); };
  const tile = (color, nombre, sm = false) => `<span class="tile${sm ? ' sm' : ''}" style="--c:${esc(color || '#8a8778')}" aria-hidden="true">${esc(inicial(nombre))}</span>`;
  const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== '' && v != null)).toString();

  function toast(msg, error = false) {
    const t = $('#toast');
    t.textContent = msg; t.classList.toggle('error', error); t.classList.add('show');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), error ? 5000 : 2600);
  }

  async function api(url, { method = 'GET', body, form } = {}) {
    const opts = { method, headers: { 'X-Requested-With': 'finanzas' } };
    if (form) opts.body = form;
    else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers['Content-Type'] = 'application/json'; }
    const r = await fetch(url, opts);
    if (r.status === 401) { location.href = '/login?next=' + encodeURIComponent(location.pathname); throw new Error('Sesión caducada'); }
    const ct = r.headers.get('content-type') || '';
    const data = ct.includes('json') ? await r.json() : null;
    if (!r.ok) throw new Error((data && data.error) || `Error ${r.status}`);
    return data;
  }
  const fallo = (e) => toast(e.message || String(e), true);

  let META = null;
  async function cargarMeta() { META = await api('/api/web/meta'); return META; }
  const catById = (id) => META.categorias.find((c) => c.id === id);
  const cuentaById = (id) => META.cuentas.find((c) => c.id === id);

  function opciones(sel, items, { valor = '', primera = null } = {}) {
    sel.innerHTML = (primera ? `<option value="${esc(primera[0])}">${esc(primera[1])}</option>` : '') +
      items.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('');
    sel.value = String(valor ?? '');
    if (sel.selectedIndex < 0 && sel.options.length) sel.selectedIndex = 0;
  }
  function opcionesCategorias(sel, { tipo = null, valor = '', primera = null } = {}) {
    const grupo = (t, label) => {
      const cs = META.categorias.filter((c) => c.tipo === t);
      return cs.length ? `<optgroup label="${label}">${cs.map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join('')}</optgroup>` : '';
    };
    sel.innerHTML = (primera ? `<option value="">${esc(primera)}</option>` : '') +
      (tipo ? META.categorias.filter((c) => c.tipo === tipo).map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join('')
        : grupo('gasto', 'Gastos') + grupo('ingreso', 'Ingresos'));
    sel.value = String(valor ?? '');
    if (sel.selectedIndex < 0 && sel.options.length) sel.selectedIndex = 0;
  }
  const catOtros = (tipo) => META.categorias.find((c) => c.tipo === tipo && /^otros/i.test(c.nombre))?.id ?? '';
  const cuentasActivas = (incluir = null) => META.cuentas.filter((c) => !c.archivada || c.id === incluir);

  // Filtros en la URL, para poder recargar o compartir la vista
  function leerURL(defs) {
    const p = new URLSearchParams(location.search);
    return Object.fromEntries(Object.entries(defs).map(([k, v]) => [k, p.get(k) ?? v]));
  }
  function escribirURL(f) { history.replaceState(null, '', location.pathname + (qs(f) ? '?' + qs(f) : '')); }

  // ------------------------------------------------------------ diálogo de movimiento
  const Mov = {
    actual: null, alGuardar: () => location.reload(), extra: {},
    abrir(mov = null, prefill = {}) {
      if (!META) return cargarMeta().then(() => this.abrir(mov, prefill));
      const f = $('#form-mov'); this.actual = mov; this.extra = {};
      const d = mov ? { tipo: mov.tipo, importe: mov.importe, descripcion: mov.descripcion, fecha: mov.fecha, notas: mov.notas,
        categoria_id: mov.categoria?.id, cuenta_id: mov.cuenta.id } : { tipo: 'gasto', fecha: hoyISO(), cuenta_id: META.cuenta_defecto, ...prefill };
      if (prefill.documento_id) this.extra.documento_id = prefill.documento_id;
      $('#mov-titulo').textContent = mov ? 'Editar movimiento' : 'Nuevo movimiento';
      f.tipo.value = d.tipo;
      f.importe.value = d.importe != null ? String(Math.abs(d.importe)).replace('.', ',') : '';
      f.descripcion.value = d.descripcion || '';
      f.fecha.value = d.fecha || hoyISO();
      f.notas.value = d.notas || '';
      opciones(f.cuenta_id, cuentasActivas(d.cuenta_id).map((c) => [c.id, c.nombre]), { valor: d.cuenta_id ?? '' });
      const catNombre = prefill.categoria && META.categorias.find((c) => c.tipo === d.tipo && c.nombre === prefill.categoria);
      opcionesCategorias(f.categoria_id, { tipo: d.tipo, valor: d.categoria_id ?? catNombre?.id ?? catOtros(d.tipo) });
      $('#mov-borrar').classList.toggle('hidden', !mov);
      const docInfo = $('#mov-doc');
      docInfo.classList.toggle('hidden', !(mov && mov.documento_id));
      if (mov && mov.documento_id) docInfo.innerHTML = `Creado desde un documento · <a href="/documentos/${mov.documento_id}/archivo" target="_blank" rel="noopener">ver archivo</a>${mov.revisar ? ' · al guardar se marca como revisado' : ''}`;
      $('#dlg-mov').showModal();
      if (!mov) setTimeout(() => f.importe.focus(), 50);
    },
    init() {
      const f = $('#form-mov');
      $$('input[name="tipo"]', f).forEach((r) => r.addEventListener('change', () => opcionesCategorias(f.categoria_id, { tipo: f.tipo.value, valor: catOtros(f.tipo.value) })));
      f.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const body = { tipo: f.tipo.value, importe: f.importe.value, descripcion: f.descripcion.value, fecha: f.fecha.value,
          notas: f.notas.value, categoria_id: f.categoria_id.value, cuenta_id: f.cuenta_id.value, ...this.extra };
        try {
          const btn = $('#mov-guardar'); btn.disabled = true;
          if (this.actual) await api(`/api/web/movimientos/${this.actual.id}`, { method: 'PUT', body });
          else await api('/api/web/movimientos', { method: 'POST', body });
          $('#dlg-mov').close(); toast(this.actual ? 'Movimiento actualizado' : 'Movimiento añadido'); this.alGuardar();
        } catch (e) { fallo(e); } finally { $('#mov-guardar').disabled = false; }
      });
      $('#mov-borrar').addEventListener('click', async () => {
        if (!this.actual || !confirm('¿Borrar este movimiento?')) return;
        try { await api(`/api/web/movimientos/${this.actual.id}`, { method: 'DELETE' }); $('#dlg-mov').close(); toast('Movimiento borrado'); this.alGuardar(); } catch (e) { fallo(e); }
      });
      $$('[data-nuevo-mov]').forEach((b) => b.addEventListener('click', () => this.abrir()));
      $('[data-abrir-mas]')?.addEventListener('click', () => $('#dlg-mas').showModal());
      // cerrar diálogos al pulsar fuera
      $$('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d) d.close(); }));
    },
  };

  function initTransferencia(alGuardar) {
    const dlg = $('#dlg-transfer'); if (!dlg) return;
    const f = $('#form-transfer');
    $('#btn-transfer')?.addEventListener('click', () => {
      const cs = cuentasActivas().map((c) => [c.id, c.nombre]);
      opciones(f.origen_id, cs, { valor: META.cuenta_defecto ?? cs[0]?.[0] });
      const ahorro = cuentasActivas().find((c) => c.tipo === 'ahorro' && String(c.id) !== f.origen_id.value);
      opciones(f.destino_id, cs, { valor: ahorro?.id ?? cs[1]?.[0] });
      f.importe.value = ''; f.descripcion.value = ''; f.fecha.value = hoyISO();
      dlg.showModal(); setTimeout(() => f.importe.focus(), 50);
    });
    f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      try {
        await api('/api/web/transferencias', { method: 'POST', body: { importe: f.importe.value, origen_id: f.origen_id.value, destino_id: f.destino_id.value, fecha: f.fecha.value, descripcion: f.descripcion.value } });
        dlg.close(); toast('Transferencia hecha'); alGuardar();
      } catch (e) { fallo(e); }
    });
  }

  // ------------------------------------------------------------ resumen
  async function initDashboard() {
    await cargarMeta();
    const hoy = new Date();
    const f = leerURL({ anio: String(hoy.getFullYear()), mes: '', cuenta: '', categoria: '' });
    opciones($('#f-anio'), META.anios.map((a) => [a, a]), { valor: f.anio });
    opciones($('#f-mes'), MESES.map((m, i) => [i + 1, m[0].toUpperCase() + m.slice(1)]), { valor: f.mes, primera: ['', 'Todo el año'] });
    opciones($('#f-cuenta'), META.cuentas.filter((c) => !c.archivada).map((c) => [c.id, c.nombre]), { valor: f.cuenta, primera: ['', 'Todas las cuentas'] });
    opcionesCategorias($('#f-categoria'), { valor: f.categoria, primera: 'Todas las categorías' });
    let serie = 'ahorro', catTipo = 'gasto', datos = null;

    const leer = () => ({ anio: $('#f-anio').value, mes: $('#f-mes').value, cuenta: $('#f-cuenta').value, categoria: $('#f-categoria').value });
    async function cargar() {
      const ff = leer(); escribirURL(ff);
      try { datos = await api('/api/web/stats?' + qs(ff)); pintar(); } catch (e) { fallo(e); }
    }
    ['#f-anio', '#f-mes', '#f-cuenta', '#f-categoria'].forEach((s) => $(s).addEventListener('change', cargar));
    $$('.kpi-tab').forEach((b) => b.addEventListener('click', () => {
      serie = b.dataset.serie;
      $$('.kpi-tab').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
      pintarGrafico();
    }));
    $$('[data-cat-tipo]').forEach((b) => b.addEventListener('click', () => {
      catTipo = b.dataset.catTipo;
      $$('[data-cat-tipo]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      pintarCategorias();
    }));
    Mov.alGuardar = async () => { await cargarMeta(); cargar(); };

    function delta(id, actual, previo, bueno, etiqueta) {
      const el = $(id);
      if (!previo) { el.textContent = `sin datos en ${etiqueta}`; el.className = 'delta'; return; }
      const pct = ((actual - previo) / Math.abs(previo)) * 100;
      if (Math.abs(pct) < 0.5) { el.textContent = `igual que en ${etiqueta}`; el.className = 'delta'; return; }
      const mejor = bueno === 'sube' ? pct > 0 : pct < 0;
      el.innerHTML = `<span class="${mejor ? 'pos' : 'neg'}">${pct > 0 ? '+' : '−'}${nfPct.format(Math.abs(pct))} %</span> vs ${esc(etiqueta)}`;
      el.className = 'delta';
    }

    function pintar() {
      const { kpis, filtros } = datos;
      const mesTxt = filtros.mes ? MESES[filtros.mes - 1] + ' ' : '';
      const cuenta = filtros.cuenta ? cuentaById(filtros.cuenta)?.nombre : null;
      const cat = filtros.categoria ? catById(filtros.categoria)?.nombre : null;
      $('#periodo').textContent = [mesTxt + filtros.anio, cuenta, cat].filter(Boolean).join(' · ');
      const prevTxt = (filtros.mes ? MES_C[filtros.mes - 1] + ' ' : '') + (filtros.anio - 1);
      $('#k-ingresos').innerHTML = moneyHTML(kpis.ingresos);
      $('#k-gastos').innerHTML = moneyHTML(kpis.gastos);
      $('#k-ahorro').innerHTML = moneyHTML(kpis.ahorro);
      $('#k-ahorro').classList.toggle('neg', kpis.ahorro < 0);
      $('#k-saldo').innerHTML = moneyHTML(kpis.saldo_total);
      delta('#d-ingresos', kpis.ingresos, kpis.ingresos_prev, 'sube', prevTxt);
      delta('#d-gastos', kpis.gastos, kpis.gastos_prev, 'baja', prevTxt);
      $('#d-ahorro').textContent = kpis.tasa_ahorro == null ? 'sin ingresos en el periodo' : `${nfPct.format(kpis.tasa_ahorro)} % de lo que ingresas`;
      $('#d-saldo').textContent = cuenta ? `en ${cuenta}, hoy` : `en ${datos.cuentas.length} cuentas, hoy`;
      $('#pres-mes').textContent = MESES[datos.presupuestos_mes - 1];
      $('#ver-todos').href = '/movimientos?' + qs({ ...leer(), tipo: 'gasto' });
      pintarGrafico(); pintarCategorias(); pintarCuentas(); pintarPresupuestos(); pintarTop();
    }

    function pintarGrafico() {
      if (!datos) return;
      const el = $('#chart-main'), leg = $('#chart-legend'), m = datos.mensual, sel = datos.filtros.mes ? datos.filtros.mes - 1 : null;
      leg.innerHTML = '';
      const labels = MES_C.map((x) => x[0].toUpperCase() + x.slice(1));
      const fmt = (v) => nfMoney0.format(v);
      const anio = datos.filtros.anio;
      if (serie === 'ahorro') {
        $('#chart-caption').textContent = `Lo que entra y lo que sale cada mes de ${anio}; la diferencia es tu ahorro`;
        const r = Charts.diverging(el, { labels, up: m.map((x) => x.ingresos), down: m.map((x) => x.gastos), above: 'Ingresos', below: 'Gastos', format: fmt, height: 240,
          mark: sel != null ? [sel] : [], markSide: 'both', markLabel: sel != null ? MESES[sel][0].toUpperCase() + MESES[sel].slice(1) : null });
        if (r.legend) leg.appendChild(r.legend);
      } else if (serie === 'ingresos' || serie === 'gastos') {
        $('#chart-caption').textContent = `${serie === 'ingresos' ? 'Ingresos' : 'Gastos'} por mes de ${anio}`;
        Charts.bars(el, { labels, values: m.map((x) => x[serie]), highlight: sel, format: fmt, height: 240,
          reference: serie === 'gastos' && datos.kpis.gasto_medio_mes ? { value: datos.kpis.gasto_medio_mes, label: `Media ${fmt(datos.kpis.gasto_medio_mes)}` } : undefined });
      } else {
        $('#chart-caption').textContent = `Saldo a final de cada mes de ${anio}`;
        const vals = datos.saldo;
        if (vals.every((v) => v == null)) { el.innerHTML = '<p class="empty">Este año todavía no ha empezado.</p>'; return; }
        const trazo = getComputedStyle(el).getPropertyValue('--chart-line').trim() || undefined;
        Charts.line(el, { labels, series: [{ name: 'Saldo', values: vals, colour: trazo }], format: fmt, height: 240, endLabel: true });
      }
    }

    function pintarCategorias() {
      if (!datos) return;
      const lista = catTipo === 'gasto' ? datos.gastos_categoria : datos.ingresos_categoria;
      const ul = $('#lista-cat');
      if (!lista.length) { ul.innerHTML = `<li class="empty">Sin ${catTipo === 'gasto' ? 'gastos' : 'ingresos'} en este periodo.</li>`; return; }
      const total = lista.reduce((a, c) => a + c.total, 0), max = lista[0].total || 1;
      ul.innerHTML = lista.slice(0, 8).map((c) => `
        <li>${tile(c.color, c.nombre)}
          <a class="name" style="text-decoration:none" href="/movimientos?${qs({ ...leer(), categoria: c.id, tipo: catTipo })}">
            <b>${esc(c.nombre)}</b><small>${c.n} ${c.n === 1 ? 'movimiento' : 'movimientos'} · ${nfPct.format((c.total / total) * 100)} %</small>
            <div class="bar" style="--c:${esc(c.color)}"><span style="width:${(c.total / max) * 100}%"></span></div>
          </a>
          <span class="val money">${money(c.total)}</span></li>`).join('') +
        (lista.length > 8 ? `<li><span></span><span class="small muted">y ${lista.length - 8} categorías más</span><span class="val money small">${money(lista.slice(8).reduce((a, c) => a + c.total, 0))}</span></li>` : '');
    }

    function pintarCuentas() {
      const ul = $('#lista-cuentas');
      if (!datos.cuentas.length) { ul.innerHTML = '<li class="empty">No hay cuentas activas.</li>'; return; }
      ul.innerHTML = datos.cuentas.map((c) => `
        <li>${tile(c.color, c.nombre)}<span class="name"><b>${esc(c.nombre)}</b><small>${esc(c.tipo_label)}</small></span>
        <span class="val money ${c.saldo < 0 ? 'neg' : c.saldo === 0 ? 'muted' : ''}">${money(c.saldo)}</span></li>`).join('');
    }

    function pintarPresupuestos() {
      const ul = $('#lista-pres');
      if (!datos.presupuestos.length) { ul.innerHTML = '<li class="empty">Aún no hay presupuestos. Ponlos en <a href="/categorias">Categorías</a> para ver aquí cuánto te queda cada mes.</li>'; return; }
      ul.innerHTML = datos.presupuestos.map((p) => {
        const pct = p.presupuesto ? (p.gastado / p.presupuesto) * 100 : 0, over = p.gastado > p.presupuesto;
        const nota = over ? `<span class="neg">${money(p.gastado - p.presupuesto)} por encima</span>` : `quedan ${money(p.presupuesto - p.gastado)}`;
        return `<li>${tile(p.color, p.nombre)}<span class="name"><b>${esc(p.nombre)}</b><small>${nota}</small>
          <div class="bar ${over ? 'over' : ''}" style="--c:${esc(p.color)}"><span style="width:${Math.min(100, pct)}%"></span></div></span>
          <span class="val money">${money(p.gastado)}<small>de ${money(p.presupuesto)}</small></span></li>`;
      }).join('');
    }

    function pintarTop() {
      const ul = $('#lista-top');
      if (!datos.top_gastos.length) { ul.innerHTML = '<li class="empty">Sin gastos en este periodo.</li>'; return; }
      ul.innerHTML = datos.top_gastos.map((m, i) => `
        <li data-i="${i}" style="cursor:pointer">${tile(m.categoria?.color, m.categoria?.nombre || m.descripcion)}
        <span class="name"><b>${esc(m.descripcion || m.categoria?.nombre || 'Gasto')}</b><small>${fechaCorta(m.fecha)} · ${esc(m.categoria?.nombre || 'Sin categoría')}</small></span>
        <span class="val money">${money(Math.abs(m.importe))}</span></li>`).join('');
      $$('#lista-top li[data-i]').forEach((li) => li.addEventListener('click', () => Mov.abrir(datos.top_gastos[+li.dataset.i])));
    }

    cargar();
  }

  // ------------------------------------------------------------ movimientos
  async function initMovimientos() {
    await cargarMeta();
    const f0 = leerURL({ q: '', anio: String(new Date().getFullYear()), mes: '', tipo: '', cuenta: '', categoria: '', revisar: '' });
    opciones($('#f-anio'), META.anios.map((a) => [a, a]), { valor: f0.anio, primera: ['todos', 'Todos los años'] });
    opciones($('#f-mes'), MESES.map((m, i) => [i + 1, m[0].toUpperCase() + m.slice(1)]), { valor: f0.mes, primera: ['', 'Todos los meses'] });
    opciones($('#f-cuenta'), META.cuentas.map((c) => [c.id, c.nombre + (c.archivada ? ' (archivada)' : '')]), { valor: f0.cuenta, primera: ['', 'Todas las cuentas'] });
    opcionesCategorias($('#f-categoria'), { valor: f0.categoria, primera: 'Todas las categorías' });
    $('#f-tipo').value = f0.tipo; $('#f-revisar').value = f0.revisar; $('#f-q').value = f0.q;

    let pagina = 1, items = [];
    const leer = () => ({ q: $('#f-q').value.trim(), anio: $('#f-anio').value, mes: $('#f-mes').value, tipo: $('#f-tipo').value,
      cuenta: $('#f-cuenta').value, categoria: $('#f-categoria').value, revisar: $('#f-revisar').value });

    async function cargar(reset = true) {
      const ff = leer(); escribirURL(ff);
      $('#btn-export').href = '/api/web/export.csv?' + qs(ff);
      if (reset) { pagina = 1; items = []; }
      try {
        const d = await api('/api/web/movimientos?' + qs({ ...ff, pagina, por_pagina: 50 }));
        items = items.concat(d.items);
        const neto = d.ingresos - d.gastos;
        $('#resumen-lista').innerHTML = `<span><b>${d.total}</b> ${d.total === 1 ? 'movimiento' : 'movimientos'}</span>
          <span>Ingresos <b class="money">${money(d.ingresos)}</b></span><span>Gastos <b class="money">${money(d.gastos)}</b></span>
          <span>Neto <b class="money ${neto < 0 ? 'neg' : ''}">${signed(neto)}</b></span>`;
        pintar();
        $('#mas').classList.toggle('hidden', items.length >= d.total);
      } catch (e) { fallo(e); }
    }

    function pintar() {
      const tb = $('#tabla');
      if (!items.length) { tb.innerHTML = '<tr><td colspan="4"><p class="empty" style="margin:16px 0">No hay movimientos con estos filtros.</p></td></tr>'; return; }
      tb.innerHTML = items.map((m, i) => {
        const esT = m.tipo === 'transferencia';
        const nombre = esT ? 'Transferencia' : m.categoria?.nombre || 'Sin categoría';
        const marcas = [m.revisar ? '<span class="pill warn">Revisar</span>' : '', m.origen === 'atajo' ? '<span class="pill neutral">iPhone</span>' : '', m.documento_id ? '<span class="pill accent">Documento</span>' : ''].join(' ');
        return `<tr data-i="${i}">
          <td class="c-fecha num">${fechaCorta(m.fecha)}</td>
          <td><div class="desc-cell">${tile(esT ? '#8a8778' : m.categoria?.color, nombre)}<div class="txt"><b>${esc(m.descripcion || nombre)}</b>
            <small>${esc(nombre)}<span class="mobile-only"> · ${fechaCorta(m.fecha)}</span> ${marcas}</small></div></div></td>
          <td class="c-cuenta"><span class="chip" style="--c:${esc(m.cuenta.color)}">${esc(m.cuenta.nombre)}</span></td>
          <td class="num"><span class="amount money ${m.importe > 0 ? 'in' : ''}">${esT ? signed(m.importe) : signed(m.importe, m.tipo)}</span></td></tr>`;
      }).join('');
    }

    $('#tabla').addEventListener('click', async (e) => {
      const tr = e.target.closest('tr[data-i]'); if (!tr) return;
      const m = items[+tr.dataset.i];
      if (m.tipo === 'transferencia') {
        if (confirm('Las transferencias no se editan. ¿Quieres borrarla (se borran los dos lados)?')) {
          try { await api(`/api/web/movimientos/${m.id}`, { method: 'DELETE' }); toast('Transferencia borrada'); cargar(); } catch (err) { fallo(err); }
        }
        return;
      }
      Mov.abrir(m);
    });
    let tq; $('#f-q').addEventListener('input', () => { clearTimeout(tq); tq = setTimeout(() => cargar(), 250); });
    ['#f-anio', '#f-mes', '#f-tipo', '#f-cuenta', '#f-categoria', '#f-revisar'].forEach((s) => $(s).addEventListener('change', () => cargar()));
    $('#mas').addEventListener('click', () => { pagina += 1; cargar(false); });
    Mov.alGuardar = () => cargar();
    initTransferencia(() => cargar());
    cargar();
  }

  // ------------------------------------------------------------ cuentas
  async function initCuentas() {
    const dlg = $('#dlg-cuenta'), f = $('#form-cuenta');
    let actual = null;
    async function pintar() {
      await cargarMeta();
      const act = META.cuentas.filter((c) => !c.archivada);
      const total = act.reduce((a, c) => a + c.saldo, 0);
      const ahorro = act.filter((c) => c.tipo === 'ahorro' || c.tipo === 'inversion').reduce((a, c) => a + c.saldo, 0);
      $('#totales').innerHTML = `<div><div class="label">Total en cuentas</div><div class="value money">${money(total)}</div></div>
        <div><div class="label">En ahorro e inversión</div><div class="value money ${ahorro === 0 ? 'muted' : ''}">${money(ahorro)}</div></div>`;
      $('#cuentas').innerHTML = META.cuentas.map((c) => `
        <button type="button" class="card account ${c.archivada ? 'archived' : ''}" data-id="${c.id}">
          <span class="head">${tile(c.color, c.nombre)}<span class="name"><b style="font-weight:500">${esc(c.nombre)}</b><br><small class="muted">${esc(c.tipo_label)}${c.archivada ? ' · archivada' : ''}${META.cuenta_defecto === c.id ? ' · por defecto' : ''}</small></span></span>
          <span class="balance money ${c.saldo < 0 ? 'neg' : c.saldo === 0 ? 'muted' : ''}">${moneyHTML(c.saldo)}</span>
          <span class="small muted">Saldo inicial ${money(c.saldo_inicial)} · <a href="/movimientos?${qs({ cuenta: c.id, anio: 'todos' })}" onclick="event.stopPropagation()">ver movimientos</a></span>
        </button>`).join('');
      $$('#cuentas [data-id]').forEach((b) => b.addEventListener('click', () => abrir(META.cuentas.find((c) => c.id === +b.dataset.id))));
    }
    function abrir(c = null) {
      actual = c;
      $('#cuenta-titulo').textContent = c ? 'Editar cuenta' : 'Nueva cuenta';
      opciones(f.tipo, Object.entries(META.tipos_cuenta), { valor: c?.tipo || 'corriente' });
      f.nombre.value = c?.nombre || ''; f.color.value = c?.color || '#6fa50f';
      f.saldo_inicial.value = c ? String(c.saldo_inicial).replace('.', ',') : '';
      f.archivada.checked = !!c?.archivada; f.defecto.checked = !!c && META.cuenta_defecto === c.id;
      $('#cuenta-borrar').classList.toggle('hidden', !c);
      dlg.showModal();
    }
    f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const body = { nombre: f.nombre.value, tipo: f.tipo.value, color: f.color.value, saldo_inicial: f.saldo_inicial.value || 0, archivada: f.archivada.checked };
      try {
        const c = actual ? await api(`/api/web/cuentas/${actual.id}`, { method: 'PUT', body }) : await api('/api/web/cuentas', { method: 'POST', body });
        if (f.defecto.checked) await api('/api/web/ajustes', { method: 'POST', body: { cuenta_defecto: c.id } });
        else if (actual && META.cuenta_defecto === actual.id) await api('/api/web/ajustes', { method: 'POST', body: { cuenta_defecto: '' } });
        dlg.close(); toast('Cuenta guardada'); pintar();
      } catch (e) { fallo(e); }
    });
    $('#cuenta-borrar').addEventListener('click', async () => {
      if (!actual || !confirm(`¿Borrar la cuenta «${actual.nombre}»?`)) return;
      try { await api(`/api/web/cuentas/${actual.id}`, { method: 'DELETE' }); dlg.close(); toast('Cuenta borrada'); pintar(); } catch (e) { fallo(e); }
    });
    $('#btn-nueva').addEventListener('click', () => abrir());
    Mov.alGuardar = pintar;
    await pintar();
    initTransferencia(pintar);
  }

  // ------------------------------------------------------------ categorías
  async function initCategorias() {
    const dlg = $('#dlg-cat'), f = $('#form-cat');
    let actual = null;
    async function pintar() {
      await cargarMeta();
      for (const tipo of ['gasto', 'ingreso']) {
        const cs = META.categorias.filter((c) => c.tipo === tipo);
        $(`#cat-${tipo}`).innerHTML = cs.length ? cs.map((c) => `
          <li data-id="${c.id}" style="cursor:pointer">${tile(c.color, c.nombre)}<span class="name"><b>${esc(c.nombre)}</b></span>
          <span class="val ${c.presupuesto ? '' : 'muted'}">${c.presupuesto ? money(c.presupuesto) + '<small>al mes</small>' : tipo === 'gasto' ? '<small>Sin presupuesto</small>' : ''}</span></li>`).join('')
          : '<li class="empty">No hay categorías.</li>';
      }
      const tp = META.categorias.reduce((a, c) => a + (c.presupuesto || 0), 0);
      $('#total-pres').textContent = tp ? `Presupuesto mensual total ${money(tp)}` : '';
      $$('[data-id]').forEach((li) => li.addEventListener('click', () => abrir(META.categorias.find((c) => c.id === +li.dataset.id))));
    }
    const togglePres = () => $('#campo-pres').classList.toggle('hidden', f.tipo.value !== 'gasto');
    $$('input[name="tipo"]', f).forEach((r) => r.addEventListener('change', togglePres));
    function abrir(c = null) {
      actual = c;
      $('#cat-titulo').textContent = c ? 'Editar categoría' : 'Nueva categoría';
      f.tipo.value = c?.tipo || 'gasto'; f.nombre.value = c?.nombre || ''; f.color.value = c?.color || '#2a7f7a';
      f.presupuesto.value = c?.presupuesto ? String(c.presupuesto).replace('.', ',') : '';
      $('#cat-borrar').classList.toggle('hidden', !c); togglePres(); dlg.showModal();
    }
    f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const body = { tipo: f.tipo.value, nombre: f.nombre.value, color: f.color.value, presupuesto: f.presupuesto.value };
      try {
        if (actual) await api(`/api/web/categorias/${actual.id}`, { method: 'PUT', body }); else await api('/api/web/categorias', { method: 'POST', body });
        dlg.close(); toast('Categoría guardada'); pintar();
      } catch (e) { fallo(e); }
    });
    $('#cat-borrar').addEventListener('click', async () => {
      if (!actual || !confirm(`¿Borrar «${actual.nombre}»? Sus movimientos pasarán a «Otros».`)) return;
      try { await api(`/api/web/categorias/${actual.id}`, { method: 'DELETE' }); dlg.close(); toast('Categoría borrada'); pintar(); } catch (e) { fallo(e); }
    });
    $('#btn-nueva').addEventListener('click', () => abrir());
    Mov.alGuardar = pintar;
    pintar();
  }

  // ------------------------------------------------------------ documentos
  async function initDocumentos() {
    await cargarMeta();
    opciones($('#doc-cuenta'), cuentasActivas().map((c) => [c.id, c.nombre]), { primera: ['', 'Por defecto'] });
    let docs = [];
    const ESTADO = { procesado: ['ok', 'Movimiento creado'], revisar: ['warn', 'Revisar'], error: ['bad', 'Error'], pendiente: ['neutral', 'Pendiente'] };
    async function pintar() {
      docs = await api('/api/web/documentos');
      $('#docs-count').textContent = docs.length ? `${docs.length} ${docs.length === 1 ? 'documento' : 'documentos'}` : '';
      const ul = $('#docs');
      if (!docs.length) { ul.innerHTML = '<li class="empty">Todavía no has subido ningún documento. También puedes enviarlos desde el iPhone con un Atajo.</li>'; return; }
      ul.innerHTML = docs.map((d, i) => {
        const [cls, txt] = ESTADO[d.estado] || ESTADO.pendiente;
        const m = d.movimiento;
        const detalle = m ? `${esc(m.descripcion)} · ${fechaCorta(m.fecha)}` : esc(d.error || '');
        return `<li data-i="${i}">${tile(d.mime === 'application/pdf' ? '#b4402d' : '#2a7f7a', d.mime === 'application/pdf' ? 'PDF' : 'Imagen')}
          <span class="name"><b>${esc(d.nombre)}</b><small>${detalle}</small>
            <small style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px;align-items:center"><span class="pill ${cls}">${txt}</span>
            ${m?.revisar ? '<span class="pill warn">Revisa el importe</span>' : ''}
            <span>${d.subido.replace('T', ' ')} · ${d.origen === 'atajo' ? 'desde el iPhone' : 'desde la web'}${d.motor ? ' · ' + (d.motor === 'claude' ? 'Claude' : 'análisis local') : ''}</span>
            <a class="btn-text" href="/documentos/${d.id}/archivo" target="_blank" rel="noopener">Ver</a>
            ${m ? '<button class="btn-text" data-acc="editar">Editar movimiento</button>' : '<button class="btn-text" data-acc="crear">Crear movimiento</button>'}
            <button class="btn-text" data-acc="reprocesar">Analizar de nuevo</button>
            <button class="btn-text" data-acc="borrar" style="color:var(--negative)">Borrar</button></small></span>
          <span class="val money ${m && m.importe > 0 ? 'pos' : ''}">${m ? signed(m.importe, m.tipo) : '—'}</span></li>`;
      }).join('');
    }
    $('#docs').addEventListener('click', async (e) => {
      const b = e.target.closest('[data-acc]'); if (!b) return;
      const d = docs[+b.closest('li').dataset.i];
      try {
        if (b.dataset.acc === 'editar') Mov.abrir(d.movimiento);
        else if (b.dataset.acc === 'crear') {
          const x = d.datos || {};
          Mov.abrir(null, { tipo: x.tipo || 'gasto', importe: x.importe, descripcion: x.descripcion || d.nombre, fecha: x.fecha || hoyISO(), categoria: x.categoria, notas: x.notas, documento_id: d.id });
        } else if (b.dataset.acc === 'reprocesar') {
          if (d.movimiento && !confirm('Se borrará el movimiento creado y se analizará otra vez. ¿Seguir?')) return;
          toast('Analizando…'); await api(`/api/web/documentos/${d.id}/reprocesar`, { method: 'POST' }); toast('Documento analizado'); pintar();
        } else if (b.dataset.acc === 'borrar') {
          if (!confirm('¿Borrar el archivo? El movimiento, si existe, se conserva.')) return;
          await api(`/api/web/documentos/${d.id}`, { method: 'DELETE' }); toast('Documento borrado'); pintar();
        }
      } catch (err) { fallo(err); }
    });
    async function subir(files) {
      if (!files.length) return;
      const form = new FormData();
      [...files].forEach((f) => form.append('archivos', f));
      if ($('#doc-cuenta').value) form.append('cuenta_id', $('#doc-cuenta').value);
      toast(`Analizando ${files.length === 1 ? 'el documento' : files.length + ' documentos'}…`);
      try {
        const res = await api('/api/web/documentos', { method: 'POST', form });
        const ok = res.filter((r) => r.estado === 'procesado').length;
        toast(ok === res.length ? `Listo: ${ok} ${ok === 1 ? 'movimiento creado' : 'movimientos creados'}` : `${ok} de ${res.length} procesados; revisa el resto`, ok !== res.length);
      } catch (e) { fallo(e); }
      $('#archivos').value = ''; pintar();
    }
    const drop = $('#drop');
    $('#archivos').addEventListener('change', (e) => subir(e.target.files));
    ['dragenter', 'dragover'].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
    drop.addEventListener('drop', (e) => subir(e.dataTransfer.files));
    Mov.alGuardar = pintar;
    pintar();
  }

  // ------------------------------------------------------------ ajustes
  function initAjustes() {
    $$('[data-copiar]').forEach((b) => b.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText($(b.dataset.copiar).textContent.trim()); toast('Copiado'); } catch { toast('No se pudo copiar: selecciónalo a mano', true); }
    }));
    $('#btn-token')?.addEventListener('click', async () => {
      if (!confirm('El token actual dejará de funcionar en tus Atajos. ¿Generar uno nuevo?')) return;
      try {
        const { token } = await api('/api/web/token', { method: 'POST' });
        const el = $('#token'); el.textContent = token;
        if (!el.nextElementSibling) {
          const b = document.createElement('button'); b.className = 'btn btn-secondary'; b.type = 'button'; b.textContent = 'Copiar';
          b.addEventListener('click', async () => { try { await navigator.clipboard.writeText(token); toast('Copiado'); } catch { toast('Selecciónalo a mano', true); } });
          el.after(b);
        }
        toast('Token nuevo generado: cópialo ahora');
      } catch (e) { fallo(e); }
    });
    $('#form-pass')?.addEventListener('submit', async (ev) => {
      ev.preventDefault(); const f = ev.target;
      try { await api('/api/web/password', { method: 'POST', body: { actual: f.actual.value, nueva: f.nueva.value } }); f.reset(); toast('Contraseña cambiada'); } catch (e) { fallo(e); }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    if ($('#form-mov')) Mov.init();
    const page = document.body.dataset.page;
    const init = { dashboard: initDashboard, movimientos: initMovimientos, cuentas: initCuentas, categorias: initCategorias, documentos: initDocumentos, ajustes: initAjustes }[page];
    if (init) Promise.resolve(init()).catch(fallo);
  });
})();
