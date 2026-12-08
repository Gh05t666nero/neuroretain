/* Demo web neuroretain: Material Design 3 (Material Web) dengan templat Lit, tanpa langkah build. */
(() => {
  'use strict';
  const { html, nothing, render, unsafeHTML, unsafeSVG, icons } = window.M3;
  const CLASS_ID = 'cls_7a';
  const SORTS = [['mean_mastery', 'Perkiraan terendah'], ['-n_review_skills', 'Terbanyak diulang'], ['display_name', 'Nama']];
  const SPLITS = [['test', 'Siswa baru, masa yang sama'], ['test_future', 'Siswa baru, periode tak terlihat']];
  const METRICS = [['auc', 'ROC AUC'], ['accuracy', 'Akurasi'], ['majority_accuracy', 'Akurasi bila selalu menebak benar'],
    ['macro_f1', 'Macro-F1'], ['log_loss', 'Log loss'], ['brier', 'Skor Brier'], ['ece', 'Galat kalibrasi (ECE)'], ['n', 'Jumlah jawaban']];
  const NAV = [['kelas', 'Kelas', 'groups'], ['ulang', 'Perlu diulang', 'replay'], ['siswa', 'Siswa', 'school'], ['model', 'Model', 'info']];
  const HEAT_STEPS = ['0–19%', '20–39%', '40–59%', '60–79%', '80–100%'];

  /* ── Data ───────────────────────────────────────────── */
  function api(path, options) {
    return fetch(path, options).then((res) => res.json().catch(() => ({})).then((body) => {
      if (res.ok) return body;
      throw { status: res.status, title: body.title || 'Galat ' + res.status, detail: body.detail || '' };
    }), () => {
      throw { status: 0, title: 'Tidak dapat menghubungi server', detail: 'Periksa apakah server demo masih berjalan, lalu coba lagi.' };
    });
  }

  /* Satu entri per path. Entri basi dimuat ulang sambil tetap menampilkan data lama supaya layar tidak berkedip. */
  const cache = new Map();
  function load(path) {
    let e = cache.get(path);
    if (!e) cache.set(path, e = {});
    if (!e.pending && (e.stale || (e.data === undefined && !e.error))) {
      e.pending = true;
      e.stale = false;
      api(path).then((data) => { e.data = data; e.error = null; }, (error) => { e.error = error; })
        .finally(() => { e.pending = false; draw(); });
    }
    return e;
  }
  function refresh(prefix) {
    cache.forEach((e, path) => { if (path.startsWith(prefix)) { e.stale = true; e.error = null; } });
    draw();
  }

  /* ── Keadaan layar dan rute (hash) ──────────────────── */
  const ui = { sort: 0, query: '', roster: null, key: '', elemen: '', tab: 0, history: null, practice: null };
  function route() {
    const raw = location.hash.replace(/^#\/?/, ''), cut = raw.indexOf('?');
    return { parts: (cut < 0 ? raw : raw.slice(0, cut)).split('/').filter(Boolean), query: new URLSearchParams(cut < 0 ? '' : raw.slice(cut + 1)) };
  }
  let queued = false;
  function draw() {
    if (queued) return;
    queued = true;
    queueMicrotask(() => { queued = false; render(app(), document.getElementById('root')); });
  }

  /* ── Format ─────────────────────────────────────────── */
  const pct = (value) => (value === null || value === undefined ? '—' : Math.round(value * 100) + '%');
  function ago(iso) {
    if (!iso) return 'belum pernah';
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 90) return 'baru saja';
    if (s < 3600) return Math.round(s / 60) + ' menit lalu';
    if (s < 86400) return Math.round(s / 3600) + ' jam lalu';
    return Math.round(s / 86400) + ' hari lalu';
  }
  const at = (skill, i) => (skill.estimates[i] ? skill.estimates[i].mastery : null);
  const horizonLabel = (days) => (days === 0 ? 'Sekarang' : days + ' hari');
  function facts(k) {
    if (k.basis === 'unavailable') return 'Model tidak mengenal soal skill ini';
    if (k.basis === 'prior_only') return 'Belum pernah dilatih; ini perkiraan awal';
    return 'Benar ' + k.n_correct + ' dari ' + k.n_practice + ', terakhir ' + ago(k.last_practiced_at);
  }

  /* ── Bagian bersama ─────────────────────────────────── */
  const icon = (name, slot) => html`<md-icon slot=${slot || nothing} aria-hidden="true">${unsafeSVG(icons[name])}</md-icon>`;
  const waiting = () => html`<md-linear-progress indeterminate aria-label="Memuat"></md-linear-progress>`;
  /* Satu skala warna untuk semua perkiraan: satu rona, makin gelap makin tinggi; angkanya selalu tertulis. */
  const heat = (value, title) => (value === null || value === undefined
    ? html`<span class="heat heat--none" title=${title || nothing}>—</span>`
    : html`<span class="heat heat--${Math.min(4, Math.floor(value * 5))}" title=${title || nothing}>${pct(value)}</span>`);
  const legend = () => html`<div class="legend" aria-hidden="true"><span>Perkiraan peluang benar</span>
    ${HEAT_STEPS.map((label, i) => html`<span class="heat heat--${i}">${label}</span>`)}</div>`;
  const avatar = (name) => html`<span class="avatar" aria-hidden="true">${name.replace(/\D/g, '') || name[0]}</span>`;
  /* Beberapa skill_id berbagi kode dan nama CCSS yang sama; nomor skill membedakannya. */
  const skillCode = (k) => k.node_code + ' (skill ' + k.skill_id + ')';
  const fact = (label, value) => html`<div><dt>${label}</dt><dd>${value}</dd></div>`;
  function head(title, sub, back, overline) {
    return html`<header class="head">
      ${back ? html`<md-icon-button href=${back} aria-label="Kembali">${icon('arrow_back')}</md-icon-button>` : nothing}
      <div>${overline ? html`<p class="overline">${overline}</p>` : nothing}<h2 class="md-typescale-headline-small">${title}</h2>${sub ? html`<p class="sub">${sub}</p>` : nothing}</div>
    </header>`;
  }
  /* Chip pilihan tunggal: semua opsi terlihat, satu selalu terpilih. */
  function choice(label, options, current, onPick) {
    return html`<div class="choice"><span class="choice__label">${label}</span>
      <md-chip-set aria-label=${label}>${options.map(([value, text]) => html`
        <md-filter-chip label=${text} .selected=${value === current} @click=${(e) => { e.currentTarget.selected = true; onPick(value); }}></md-filter-chip>`)}
      </md-chip-set></div>`;
  }
  function notice(title, detail, actions, error) {
    return html`<md-filled-card class="card notice ${error ? 'notice--error' : ''}" role=${error ? 'alert' : 'status'}>
      <h2 class="md-typescale-title-large">${error ? icon('error') : nothing}${title}</h2>
      <p>${detail}</p>
      ${actions ? html`<div class="actions">${actions}</div>` : nothing}
    </md-filled-card>`;
  }
  /* Mengembalikan templat galat atau memuat bila ada entri yang belum siap; null bila semua siap. */
  function gate(entries, backHref, backLabel) {
    const failed = entries.find((e) => e.error && e.data === undefined);
    if (failed) {
      const retry = () => { entries.forEach((e) => { if (e.error) e.error = null; }); draw(); };
      return notice(failed.error.title, failed.error.detail, html`
        ${failed.error.status === 404 ? nothing : html`<md-filled-button @click=${retry}>Coba lagi</md-filled-button>`}
        ${backHref ? html`<md-text-button href=${backHref}>${backLabel}</md-text-button>` : nothing}`, true);
    }
    return entries.every((e) => e.data !== undefined) ? null : waiting();
  }
  function skillItem(k, href, selected) {
    return html`<md-list-item type=${href ? 'link' : 'text'} href=${href || nothing} class=${selected ? 'is-selected' : ''} aria-current=${selected ? 'true' : nothing}>
      <div slot="overline">${skillCode(k)}</div>
      <div slot="headline">${k.node_name}</div>
      <div slot="supporting-text">${facts(k)}</div>
      <div slot="end" class="est">${heat(at(k, 0), 'Perkiraan sekarang')}${k.estimates.length > 1 && k.basis !== 'unavailable'
        ? html`<small>${k.estimates[k.estimates.length - 1].horizon_days} hari ${pct(k.estimates[k.estimates.length - 1].mastery)}</small>` : nothing}</div>
    </md-list-item>`;
  }

  function shell(active, title, content, cls) {
    return html`<div class="app">
      <nav class="rail" aria-label="Navigasi utama">
        <a class="brand" id="brand" href="#/" aria-label="neuroretain, ke beranda">${icon('calculate')}<md-ripple for="brand"></md-ripple><md-focus-ring for="brand"></md-focus-ring></a>
        ${NAV.map(([id, label, name]) => html`
        <a class="rail__item" id="nav-${id}" href="#/${id}" aria-current=${active === id ? 'page' : nothing}>
          <span class="rail__pill"><md-ripple for="nav-${id}"></md-ripple>${icon(active === id && icons[name + '_fill'] ? name + '_fill' : name)}</span>
          <span>${label}</span>
          <md-focus-ring for="nav-${id}" inward></md-focus-ring>
        </a>`)}
      </nav>
      <div class="main">
        <header class="bar">
          <h1 class="md-typescale-headline-small">${title}</h1>
          <span class="marker" title="Kelas, siswa, dan riwayat dibuat ulang tiap server dinyalakan.">${icon('info')}Data siswa sintetis</span>
        </header>
        <main class="page ${cls || ''}">${content}</main>
      </div>
    </div>`;
  }
  const col = (content, cls) => html`<div class="col ${cls || ''}">${content}</div>`;

  /* ── Beranda ────────────────────────────────────────── */
  function viewBeranda() {
    return shell('', 'neuroretain', col(html`
      <div class="intro">
        <p class="display">Siapa perlu mengulang apa?</p>
        <p class="lead">Dari riwayat jawaban, model memperkirakan peluang tiap siswa menjawab benar per skill matematika. Semua siswa di demo ini sintetis.</p>
      </div>
      <div class="roles">
        <md-filled-card class="card card--hero role">${icon('groups_fill')}
          <h2 class="md-typescale-headline-small">Guru</h2><p>Lihat peta kelas per elemen Fase D dan daftar skill yang perlu diulang tiap siswa.</p>
          <div class="actions"><md-filled-tonal-button href="#/kelas">Buka dasbor kelas</md-filled-tonal-button></div>
        </md-filled-card>
        <md-filled-card class="card card--tonal role">${icon('school_fill')}
          <h2 class="md-typescale-headline-small">Siswa</h2><p>Pilih nama samaran, lihat skill yang disarankan diulang, lalu berlatih.</p>
          <div class="actions"><md-filled-button href="#/siswa">Pilih siswa</md-filled-button></div>
        </md-filled-card>
        <md-filled-card class="card role">${icon('info_fill')}
          <h2 class="md-typescale-headline-small">Tentang model</h2><p>Metrik uji, cara membaca angka, dan keterbatasannya.</p>
          <div class="actions"><md-outlined-button href="#/model">Buka kartu model</md-outlined-button></div>
        </md-filled-card>
      </div>`));
  }

  /* ── Guru: kelas dan rincian siswa ──────────────────── */
  function historyItems(studentId) {
    const hst = ui.history || (ui.history = { items: [], cursor: '', more: true, error: null, pending: false });
    const more = () => {
      hst.pending = true;
      api('/v1/students/' + studentId + '/interactions?limit=20&cursor=' + hst.cursor).then((page) => {
        hst.items = hst.items.concat(page.items);
        hst.cursor = page.next_cursor || '';
        hst.more = !!page.next_cursor;
        hst.error = null;
      }, (error) => { hst.error = error; }).finally(() => { hst.pending = false; draw(); });
    };
    if (!hst.items.length && hst.more && !hst.pending && !hst.error) more();
    return html`<md-list>${hst.items.map((item) => html`<md-list-item>
        ${icon(item.correct ? 'check_circle' : 'cancel', 'start')}
        <div slot="headline">${item.correct ? 'Benar' : 'Salah'}, soal ${item.problem_id}</div>
        <div slot="supporting-text">Skill ${item.skill_ids.join(', ')}${item.hint_count ? ', ' + item.hint_count + ' bantuan' : ''}</div>
        <div slot="trailing-supporting-text">${ago(item.end_time)}</div>
      </md-list-item>`)}</md-list>
      ${hst.error ? html`<p class="empty" role="alert">${hst.error.title}</p>` : nothing}
      ${hst.pending ? waiting() : hst.more ? html`<div class="actions actions--center"><md-text-button @click=${more}>${hst.error ? 'Coba lagi' : 'Muat lagi'}</md-text-button></div>` : nothing}`;
  }
  function studentDetail(studentId) {
    const base = '/v1/students/' + studentId;
    const summary = load(base), mastery = load(base + '/mastery'), recs = load(base + '/review-recommendations?limit=200');
    const blocked = gate([summary, mastery, recs], '#/kelas', 'Kembali ke kelas');
    if (blocked) return html`<md-filled-card class="card pane pane--detail">${head('Rincian siswa', '', '#/kelas')}${blocked}</md-filled-card>`;
    const s = summary.data, review = new Set(recs.data.items.map((r) => r.skill.skill_id));
    const shown = mastery.data.skills.filter((k) => !ui.elemen || k.elemen === ui.elemen);
    const practiced = shown.filter((k) => k.basis === 'practiced').sort((a, b) => at(a, 0) - at(b, 0));
    const groups = [practiced.filter((k) => review.has(k.skill_id)), practiced.filter((k) => !review.has(k.skill_id)), shown.filter((k) => k.basis !== 'practiced')];
    const tabs = ['Diulang (' + groups[0].length + ')', 'Dilatih (' + groups[1].length + ')', 'Belum (' + groups[2].length + ')', 'Riwayat'];
    const empties = ['Tidak ada skill di bawah ambang ' + pct(recs.data.rule.below) + '.', 'Tidak ada.', 'Tidak ada.'];
    const pick = (name) => (e) => { ui.elemen = e.currentTarget.selected ? name : ''; draw(); };
    return html`<md-filled-card class="card pane pane--detail">
      ${head(s.display_name, '', '#/kelas', s.student_id)}
      <dl class="facts">${fact('Perkiraan rata-rata', pct(s.mean_mastery))}${fact('Jawaban benar', s.n_correct + '/' + s.n_interactions)}${fact('Terakhir aktif', ago(s.last_interaction_at))}</dl>
      <md-chip-set aria-label="Saring elemen Fase D">${s.mastery_by_elemen.map((e) => html`
        <md-filter-chip label=${e.elemen} .selected=${ui.elemen === e.elemen} @click=${pick(e.elemen)}></md-filter-chip>`)}</md-chip-set>
      <md-tabs .activeTabIndex=${ui.tab} @change=${(e) => { ui.tab = e.target.activeTabIndex; draw(); }}>
        ${tabs.map((label) => html`<md-secondary-tab>${label}</md-secondary-tab>`)}
      </md-tabs>
      <div class="scroll">${ui.tab === 3 ? historyItems(studentId)
        : groups[ui.tab].length ? html`<md-list>${groups[ui.tab].map((k) => skillItem(k))}</md-list>` : html`<p class="empty">${empties[ui.tab]}</p>`}</div>
    </md-filled-card>`;
  }
  function classSummary(all) {
    const recs = load('/v1/classes/' + CLASS_ID + '/review-recommendations?limit=1000');
    const mean = all.reduce((sum, s) => sum + s.mean_mastery, 0) / (all.length || 1);
    const pairs = all.reduce((sum, s) => sum + s.n_review_skills, 0);
    let ranking = gate([recs]);
    if (!ranking) {
      const bySkill = new Map();
      recs.data.items.forEach((r) => { const e = bySkill.get(r.skill.skill_id) || { skill: r.skill, n: 0 }; e.n += 1; bySkill.set(r.skill.skill_id, e); });
      const top = [...bySkill.values()].sort((a, b) => b.n - a.n).slice(0, 5), rule = recs.data.rule;
      ranking = top.length ? html`<p class="sub">Jumlah siswa dengan perkiraan ${rule.horizon_days ? rule.horizon_days + ' hari' : 'sekarang'} di bawah ${pct(rule.below)}, dari ${all.length} siswa.</p>
        <ol class="rank">${top.map((e) => html`<li title="${e.skill.node_name}: ${e.n} dari ${all.length} siswa">
          <span class="rank__name"><span class="code">${skillCode(e.skill)}</span> ${e.skill.node_name}</span><span class="rank__n">${e.n} siswa</span>
          <span class="rank__bar"><i style="width:${(e.n / all.length) * 100}%"></i></span>
        </li>`)}</ol>` : html`<p class="empty">Tidak ada skill di bawah ambang.</p>`;
    }
    return html`<div class="summary">
      <md-filled-card class="card card--hero">
        <h2 class="md-typescale-title-medium">Perkiraan rata-rata kelas</h2>
        <p class="display display--number">${pct(mean)}</p>
        <p>Peluang menjawab benar pada percobaan pertama, dirata-rata atas ${all.length} siswa dan skill yang pernah mereka latih. Ada ${pairs} pasangan siswa–skill di bawah ambang.</p>
        <div class="actions"><md-filled-tonal-button href="#/ulang">Buka daftar perlu diulang</md-filled-tonal-button></div>
      </md-filled-card>
      <md-filled-card class="card">
        <h2 class="md-typescale-title-large">Paling banyak perlu diulang</h2>
        ${ranking}
      </md-filled-card>
    </div>`;
  }
  function viewKelas(studentId) {
    const roster = load('/v1/classes/' + CLASS_ID + '/students?sort=' + encodeURIComponent(SORTS[ui.sort][0]));
    if (roster.data) ui.roster = roster.data; // pertahankan tabel lama saat urutan diganti
    const blocked = ui.roster ? null : gate([roster]);
    if (blocked) return shell('kelas', 'Kelas 7A', col(blocked));
    const all = ui.roster.items, students = all.filter((s) => s.display_name.toLowerCase().includes(ui.query.toLowerCase()));
    const elemen = all.length ? all[0].mastery_by_elemen.map((e) => e.elemen) : [];
    const table = html`<md-filled-card class="card">
      <div class="card__head">
        <h2 class="md-typescale-title-large">Siswa per elemen Fase D</h2>
        <label class="search">${icon('search')}<input type="search" placeholder="Cari siswa" aria-label="Cari siswa" .value=${ui.query} @input=${(e) => { ui.query = e.target.value; draw(); }}></label>
      </div>
      <div class="toolbar">${choice('Urutkan', SORTS.map((sort, i) => [i, sort[1]]), ui.sort, (i) => { ui.sort = i; draw(); })}${legend()}</div>
      ${students.length ? html`<div class="table-wrap"><table class="table table--grid">
        <thead><tr><th scope="col">Siswa</th>${elemen.map((name) => html`<th scope="col" class="num">${name}</th>`)}<th scope="col" class="num">Rata-rata</th></tr></thead>
        <tbody>${students.map((s) => html`<tr class=${s.student_id === studentId ? 'is-selected' : ''} @click=${() => { location.hash = '#/kelas/' + s.student_id; }}>
          <th scope="row"><a class="who" href="#/kelas/${s.student_id}" aria-current=${s.student_id === studentId ? 'true' : nothing}>${avatar(s.display_name)}
            <span><span class="who__name">${s.display_name}</span><small>${s.n_review_skills} skill perlu diulang</small></span></a></th>
          ${s.mastery_by_elemen.map((e) => html`<td class="num">${heat(e.mean_mastery, e.n_skills_practiced
            ? e.elemen + ': ' + pct(e.mean_mastery) + ', rata-rata ' + e.n_skills_practiced + ' skill yang pernah dilatih' : e.elemen + ': belum ada skill yang dilatih')}</td>`)}
          <td class="num"><b class="avg">${pct(s.mean_mastery)}</b></td>
        </tr>`)}</tbody>
      </table></div>` : html`<p class="empty">Tidak ada siswa yang cocok dengan "${ui.query}".</p>`}
    </md-filled-card>`;
    return shell('kelas', 'Kelas 7A', [col(html`${classSummary(all)}${table}`, 'col--list'), studentId ? studentDetail(studentId) : nothing], studentId ? 'has-detail' : '');
  }

  /* ── Guru: perlu diulang ────────────────────────────── */
  function viewUlang(query) {
    const days = query.get('h') === null ? 7 : Number(query.get('h')), below = query.get('ambang') === null ? 0.5 : Number(query.get('ambang'));
    const set = (d, b) => { location.hash = '#/ulang?h=' + d + '&ambang=' + b; };
    const recs = load('/v1/classes/' + CLASS_ID + '/review-recommendations?limit=200&horizon_days=' + encodeURIComponent(days) + '&below=' + encodeURIComponent(below));
    const withCurrent = (values, value) => (values.includes(value) ? values : values.concat([value]));
    let content;
    if (recs.error && recs.data === undefined) {
      content = notice(recs.error.title, recs.error.detail, recs.error.status === 422
        ? html`<md-filled-button @click=${() => set(7, 0.5)}>Kembali ke 7 hari, 50%</md-filled-button>`
        : html`<md-filled-button @click=${() => { recs.error = null; draw(); }}>Coba lagi</md-filled-button>`, true);
    } else if (!recs.data) {
      content = waiting();
    } else if (!recs.data.items.length) {
      content = notice('Tidak ada yang perlu diulang', 'Tidak ada skill yang pernah dilatih dengan perkiraan di bawah ' + pct(below) + ' pada horizon ini. Coba naikkan ambangnya.');
    } else {
      const items = recs.data.items;
      content = html`<md-filled-card class="card">
        <div class="card__head"><h2 class="md-typescale-title-large">${recs.data.n_total} pasangan siswa–skill</h2>
          ${recs.data.n_total > items.length ? html`<span class="sub">Ditampilkan ${items.length} dengan perkiraan terendah</span>` : nothing}</div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th scope="col">Siswa</th><th scope="col">Skill</th><th scope="col" class="num">Sekarang</th>
            ${days ? html`<th scope="col" class="num">${days} hari</th>` : nothing}<th scope="col" class="num">Benar dari latihan</th><th scope="col" class="num">Terakhir dilatih</th></tr></thead>
          <tbody>${items.map((r) => html`<tr>
            <th scope="row"><a class="who" href="#/kelas/${r.student_id}">${avatar(r.display_name)}<span class="who__name">${r.display_name}</span></a></th>
            <td><span class="code">${skillCode(r.skill)}</span><span class="skill">${r.skill.node_name}</span><small>${r.skill.elemen}</small></td>
            <td class="num">${heat(at(r.skill, 0))}</td>
            ${days ? html`<td class="num">${heat(at(r.skill, 1))}</td>` : nothing}
            <td class="num">${r.skill.n_correct} dari ${r.skill.n_practice}</td><td class="num">${ago(r.skill.last_practiced_at)}</td>
          </tr>`)}</tbody>
        </table></div>
      </md-filled-card>`;
    }
    return shell('ulang', 'Perlu diulang', col(html`
      <md-filled-card class="card">
        <p class="lead">Skill yang pernah dilatih dan perkiraannya di bawah ambang, dari yang terendah. Ambang ini asumsi, bukan hasil validasi; baca bersama jumlah latihan dan jumlah benar.</p>
        <div class="toolbar">
          ${choice('Perkiraan pada', withCurrent([0, 1, 3, 7, 14], days).map((d) => [d, horizonLabel(d)]), days, (d) => set(d, below))}
          ${choice('Ambang di bawah', withCurrent([0.4, 0.5, 0.6, 0.7], below).map((b) => [b, pct(b)]), below, (b) => set(days, b))}
        </div>
      </md-filled-card>
      ${content}`));
  }

  /* ── Siswa ──────────────────────────────────────────── */
  function viewPilihSiswa() {
    const roster = load('/v1/classes/' + CLASS_ID + '/students?sort=display_name');
    return shell('siswa', 'Siswa', col(html`<md-filled-card class="card card--narrow">
      ${head('Pilih nama samaran', 'Demo ini tanpa login. Pilih salah satu siswa sintetis untuk melihat skill yang disarankan diulang.')}
      ${gate([roster]) || html`<md-list>${roster.data.items.map((s) => html`
        <md-list-item type="link" href="#/siswa/${s.student_id}">
          <span slot="start">${avatar(s.display_name)}</span>
          <div slot="headline">${s.display_name}</div><div slot="supporting-text">${s.n_review_skills} skill disarankan diulang</div>
          <div slot="end">${heat(s.mean_mastery, 'Perkiraan rata-rata')}</div>
        </md-list-item>`)}</md-list>`}
    </md-filled-card>`));
  }
  function practice(studentId, skill, practiceItems) {
    const p = ui.practice || (ui.practice = { phase: 'idle' });
    const serve = () => {
      if (p.before === undefined) p.before = at(skill, 0);
      Object.assign(p, { phase: 'loading', item: null, choice: null, result: null, sendError: null });
      draw();
      api('/v1/students/' + studentId + '/practice-item?skill_id=' + skill.skill_id).then(
        (item) => Object.assign(p, { phase: 'question', item }), (error) => Object.assign(p, { phase: 'error', error })).finally(draw);
    };
    const submit = () => {
      if (p.choice === null || p.sending) return;
      Object.assign(p, { sending: true, sendError: null });
      draw();
      api('/v1/students/' + studentId + '/practice-answers', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ticket: p.item.ticket, selected_option: p.choice }) }).then(
        (result) => { Object.assign(p, { phase: 'feedback', result, answered: true }); refresh('/v1/students/' + studentId); refresh('/v1/classes/'); },
        (error) => { p.sendError = error; }).finally(() => { p.sending = false; draw(); });
    };
    const header = html`<md-filled-card class="card">
      ${head(skill.node_name, skill.elemen, '#/siswa/' + studentId, skillCode(skill))}
      <dl class="facts">
        ${!p.answered ? fact('Perkiraan sekarang', pct(at(skill, 0))) : fact('Perkiraan sebelum → sesudah', pct(p.before) + ' → ' + pct(at(skill, 0)))}
        ${fact('Perkiraan 7 hari', pct(at(skill, 1)))}${fact('Benar dari latihan', skill.n_correct + '/' + skill.n_practice)}${fact('Terakhir dilatih', ago(skill.last_practiced_at))}
      </dl>
      ${p.phase === 'idle' ? html`<div class="actions"><md-filled-button ?disabled=${!practiceItems} @click=${serve}>${icon('play_arrow', 'icon')}Mulai latihan</md-filled-button></div>
        ${practiceItems ? nothing : html`<p class="empty">Tidak ada soal latihan untuk skill ini di server.</p>`}` : nothing}
    </md-filled-card>`;
    if (p.phase === 'idle') return header;
    if (p.phase === 'loading') return html`${header}<md-filled-card class="card">${waiting()}</md-filled-card>`;
    if (p.phase === 'error') {
      return html`${header}${notice(p.error.title, p.error.detail, p.error.status === 0 ? html`<md-filled-button @click=${serve}>Coba lagi</md-filled-button>` : null, true)}`;
    }
    const done = p.phase === 'feedback', r = p.result;
    /* body_html dan opsi sudah dibersihkan server (daftar tag yang diizinkan, tanpa atribut). */
    return html`${header}
      <md-filled-card class="card question">
        ${p.item.repeated ? html`<p class="sub">Semua soal skill ini sudah pernah dijawab; soal diulang.</p>` : nothing}
        <div class="question__body">${unsafeHTML(p.item.body_html)}</div>
        <div class="options" role="radiogroup" aria-label="Pilihan jawaban">${p.item.options.map((option, i) => html`
          <label class="option ${p.choice === i ? 'is-chosen' : ''} ${done && i === r.correct_option ? 'is-correct' : ''}">
            <md-radio name="opsi" value=${i} .checked=${p.choice === i} ?disabled=${done} @change=${() => { p.choice = i; draw(); }}></md-radio>
            <span class="option__text">${unsafeHTML(option)}</span>
            ${done && i === r.correct_option ? html`<span class="option__mark">Jawaban benar</span>` : done && i === r.selected_option ? html`<span class="option__mark">Pilihanmu</span>` : nothing}
          </label>`)}</div>
        ${done ? html`<p class="verdict ${r.correct ? 'verdict--good' : 'verdict--bad'}" role="status">${icon(r.correct ? 'check_circle' : 'cancel')}${r.correct ? 'Benar' : 'Belum benar'}. Jawabanmu tercatat.</p>` : nothing}
        ${p.sendError ? html`<p class="verdict verdict--bad" role="alert">${icon('error')}${p.sendError.title}. Pilihanmu belum hilang; kirim lagi.</p>` : nothing}
        <div class="actions">${done
          ? html`<md-filled-button @click=${serve}>Soal berikutnya</md-filled-button><md-outlined-button @click=${() => { ui.practice = { phase: 'idle', before: p.before, answered: true }; draw(); }}>Selesai</md-outlined-button>`
          : html`<md-filled-button ?disabled=${p.choice === null || p.sending} @click=${submit}>Kirim jawaban</md-filled-button><md-text-button ?disabled=${p.sending} @click=${serve}>Lewati</md-text-button>`}</div>
        <p class="caption">${p.item.attribution}</p>
      </md-filled-card>`;
  }
  function viewSiswa(studentId, skillId) {
    const base = '/v1/students/' + studentId;
    const summary = load(base), mastery = load(base + '/mastery?practiced_only=true'), recs = load(base + '/review-recommendations?limit=200'), catalog = load('/v1/skills');
    const blocked = gate([summary, mastery, recs, catalog], '#/siswa', 'Pilih siswa lain');
    if (blocked) return shell('siswa', 'Siswa', col(blocked));
    const s = summary.data, review = new Set(recs.data.items.map((r) => r.skill.skill_id));
    const items = new Map(catalog.data.items.map((k) => [k.skill_id, k.practice_items]));
    const skills = mastery.data.skills.filter((k) => k.basis === 'practiced').sort((a, b) => at(a, 0) - at(b, 0));
    const groups = [['Disarankan diulang', skills.filter((k) => review.has(k.skill_id)), 'Tidak ada skill di bawah ambang ' + pct(recs.data.rule.below) + '.'],
      ['Pernah dilatih', skills.filter((k) => !review.has(k.skill_id)), 'Tidak ada.']];
    const chosen = skills.find((k) => String(k.skill_id) === skillId);
    const list = html`<md-filled-card class="card pane pane--list">
      ${head(s.display_name, '', '#/siswa', s.student_id)}
      <div class="scroll">${groups.map(([title, members, empty]) => html`
        <h3 class="section">${title} (${members.length})</h3>
        ${members.length ? html`<md-list>${members.map((k) => skillItem(k, '#/siswa/' + studentId + '/' + k.skill_id, chosen === k))}</md-list>` : html`<p class="empty">${empty}</p>`}`)}</div>
    </md-filled-card>`;
    let detail;
    if (chosen) {
      detail = practice(studentId, chosen, items.get(chosen.skill_id));
    } else if (skillId) {
      detail = notice('Skill tidak ditemukan', 'Skill ini belum pernah kamu latih, jadi belum ada di daftar.', html`<md-text-button href="#/siswa/${studentId}">Kembali ke daftar skill</md-text-button>`);
    } else {
      const next = groups[0][1].find((k) => items.get(k.skill_id)) || skills.find((k) => items.get(k.skill_id));
      detail = html`<md-filled-card class="card card--hero">
          <h2 class="md-typescale-title-medium">Halo, ${s.display_name}</h2>
          <p class="display">${groups[0][1].length ? groups[0][1].length + ' skill disarankan diulang' : 'Tidak ada skill di bawah ambang'}</p>
          ${next ? html`<p>Mulai dari <b>${next.node_name}</b>: perkiraannya ${pct(at(next, 0))}, ${facts(next).toLowerCase()}.</p>
            <div class="actions"><md-filled-tonal-button href="#/siswa/${studentId}/${next.skill_id}">${icon('play_arrow', 'icon')}Latih skill ini</md-filled-tonal-button></div>`
          : html`<p>Belum ada skill dengan soal latihan di server.</p>`}
        </md-filled-card>
        <md-filled-card class="card">
          <dl class="facts">${fact('Perkiraan rata-rata', pct(s.mean_mastery))}${fact('Jawaban benar', s.n_correct + '/' + s.n_interactions)}${fact('Terakhir aktif', ago(s.last_interaction_at))}</dl>
          <p class="sub">Persen di tiap skill adalah perkiraan peluang menjawab benar pada percobaan pertama, bukan nilai. Baca bersama jumlah benar dan kapan terakhir dilatih.</p>
        </md-filled-card>`;
    }
    return shell('siswa', 'Siswa', [list, col(detail, 'col--detail')], skillId ? 'has-detail split' : 'split');
  }

  /* ── Tentang model ──────────────────────────────────── */
  function viewModel() {
    const card = load('/v1/model'), blocked = gate([card]);
    if (blocked) return shell('model', 'Tentang model', col(blocked));
    const m = card.data;
    const number = (key, value) => (value === undefined ? '—' : key === 'n' ? Math.round(value).toLocaleString('id-ID') : value.toFixed(3).replace('.', ','));
    const splits = SPLITS.filter(([key]) => m.metrics[key]);
    return shell('model', 'Tentang model', col(html`
      <md-filled-card class="card card--hero">
        <h2 class="md-typescale-title-medium">${m.name}</h2>
        <p class="display">${m.target}</p>
        <dl class="facts">
          ${fact('Dibuat', new Date(m.created_at).toLocaleDateString('id-ID', { dateStyle: 'long' }))}${fact('Skill', m.n_skills)}
          ${fact('Soal', m.n_items.toLocaleString('id-ID'))}${fact('Horizon terjauh', m.max_horizon_days + ' hari')}${fact('Sidik sha256', m.sha256.slice(0, 12))}
        </dl>
      </md-filled-card>
      <div class="pair">
      <md-filled-card class="card">
        <h2 class="md-typescale-title-large">Kinerja pada data uji</h2>
        <p class="sub">Siswa di data uji tidak pernah dilihat saat pelatihan. Kolom kedua berisi siswa yang mulai setelah periode data latih.</p>
        ${splits.length ? html`<div class="table-wrap"><table class="table table--narrow">
          <thead><tr><th scope="col">Metrik</th>${splits.map(([, label]) => html`<th scope="col" class="num">${label}</th>`)}</tr></thead>
          <tbody>${METRICS.map(([key, label]) => html`<tr><th scope="row">${label}</th>${splits.map(([split]) => html`<td class="num">${number(key, m.metrics[split][key])}</td>`)}</tr>`)}</tbody>
        </table></div>` : html`<p class="empty">Manifest model ini tidak memuat metrik uji.</p>`}
        <p class="caption">Model dilatih pada FoundationalASSIST (arXiv:2602.00070, CC BY-NC 4.0). Siswa di demo ini sintetis.</p>
      </md-filled-card>
        <div class="stack">
        <md-filled-card class="card card--tonal">
          <h2 class="md-typescale-title-large">Cara membaca angka</h2>
          <ul class="prose">
            <li>Perkiraan adalah peluang menjawab benar pada percobaan pertama tanpa bantuan, dirata-rata atas soal skill itu.</li>
            <li>Selalu baca bersama jumlah latihan, jumlah benar, dan kapan terakhir dilatih.</li>
            <li>Skill yang belum pernah dilatih hanya punya perkiraan awal; skill tanpa soal yang dikenal model tidak punya perkiraan.</li>
          </ul>
        </md-filled-card>
        <md-filled-card class="card">
          <h2 class="md-typescale-title-large">Keterbatasan</h2>
          <ul class="prose">${m.limitations.map((text) => html`<li>${text}</li>`)}</ul>
        </md-filled-card>
        </div>
      </div>`));
  }

  /* ── Akar ───────────────────────────────────────────── */
  function app() {
    const { parts, query } = route(), key = parts.join('/');
    if (key !== ui.key) Object.assign(ui, { key, elemen: '', tab: 0, history: null, practice: null });
    const health = load('/v1/health'), down = gate([health]);
    if (down) return shell('', 'neuroretain', col(down));
    if (parts[0] === 'kelas') return viewKelas(parts[1]);
    if (parts[0] === 'ulang') return viewUlang(query);
    if (parts[0] === 'siswa') return parts[1] ? viewSiswa(parts[1], parts[2]) : viewPilihSiswa();
    if (parts[0] === 'model') return viewModel();
    if (parts.length) return shell('', 'neuroretain', col(notice('Halaman tidak ditemukan', 'Alamat ini tidak dikenal.', html`<md-filled-button href="#/">Ke beranda</md-filled-button>`)));
    return viewBeranda();
  }
  window.addEventListener('hashchange', draw);
  draw();
})();
