/* Demo web neuroretain: Material Design 3 (Material Web) dengan templat Lit, tanpa langkah build. */
(() => {
  'use strict';
  const { html, nothing, render, unsafeHTML, unsafeSVG, icons } = window.M3;
  const CLASS_ID = 'cls_7a';
  const SORTS = [['mean_mastery', 'Perkiraan terendah'], ['-n_review_skills', 'Terbanyak diulang'], ['display_name', 'Nama']];
  const SPLITS = [['test', 'Siswa baru, masa yang sama'], ['test_future', 'Siswa baru, periode tak terlihat']];
  const METRICS = [['auc', 'ROC AUC'], ['accuracy', 'Akurasi'], ['majority_accuracy', 'Akurasi bila selalu menebak benar'],
    ['macro_f1', 'Macro-F1'], ['log_loss', 'Log loss'], ['brier', 'Skor Brier'], ['ece', 'Galat kalibrasi (ECE)'], ['n', 'Jumlah jawaban']];
  const NAV = [['kelas', 'Kelas', 'groups'], ['ulang', 'Perlu diulang', 'replay'], ['siswa', 'Siswa', 'person'], ['model', 'Model', 'info']];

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
  /* Beberapa skill_id berbagi kode dan nama CCSS yang sama; nomor skill membedakannya. */
  const skillName = (k) => html`<b>${k.node_code}</b> ${k.node_name} <span class="muted">#${k.skill_id}</span>`;
  function facts(k) {
    if (k.basis === 'unavailable') return 'Model tidak mengenal soal skill ini';
    if (k.basis === 'prior_only') return 'Perkiraan awal, belum pernah dilatih';
    const last = k.estimates[k.estimates.length - 1];
    return (k.estimates.length > 1 ? last.horizon_days + ' hari ' + pct(last.mastery) + ' · ' : '') + 'benar ' + k.n_correct + '/' + k.n_practice + ' · ' + ago(k.last_practiced_at);
  }

  /* ── Bagian bersama ─────────────────────────────────── */
  const icon = (name, slot) => html`<md-icon slot=${slot || nothing} aria-hidden="true">${unsafeSVG(icons[name])}</md-icon>`;
  const waiting = () => html`<md-linear-progress indeterminate aria-label="Memuat"></md-linear-progress>`;
  const meter = (value) => html`<span class="meter" aria-hidden="true"><i style="width:${Math.round((value || 0) * 100)}%"></i></span>`;
  function head(title, sub, back) {
    return html`<header class="head">
      ${back ? html`<md-icon-button href=${back} aria-label="Kembali">${icon('arrow_back')}</md-icon-button>` : nothing}
      <div><h1 class="md-typescale-title-large">${title}</h1>${sub ? html`<p class="sub">${sub}</p>` : nothing}</div>
    </header>`;
  }
  function notice(title, detail, actions, error) {
    return html`<md-filled-card class="notice ${error ? 'notice--error' : ''}" role=${error ? 'alert' : 'status'}>
      <h2 class="md-typescale-title-medium">${error ? icon('error') : nothing}${title}</h2>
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
        ${failed.error.status === 404 ? nothing : html`<md-filled-tonal-button @click=${retry}>Coba lagi</md-filled-tonal-button>`}
        ${backHref ? html`<md-text-button href=${backHref}>${backLabel}</md-text-button>` : nothing}`, true);
    }
    return entries.every((e) => e.data !== undefined) ? null : waiting();
  }

  function shell(active, role, panes, cls) {
    return html`<div class="app">
      <nav class="nav" aria-label="Navigasi utama">${NAV.map(([id, label, name]) => html`
        <a class="nav__item" id="nav-${id}" href="#/${id}" aria-current=${active === id ? 'page' : nothing}>
          <span class="nav__pill"><md-ripple for="nav-${id}"></md-ripple>${icon(active === id && icons[name + '_fill'] ? name + '_fill' : name)}</span>
          <span class="md-typescale-label-medium">${label}</span>
          <md-focus-ring for="nav-${id}" inward></md-focus-ring>
        </a>`)}
      </nav>
      <div class="body">
        <header class="top">
          <a class="top__title md-typescale-title-large" href="#/">neuroretain</a>
          <span class="top__role md-typescale-title-small">${role}</span>
          <span class="marker md-typescale-label-medium" title="Kelas, siswa, dan riwayat dibuat ulang tiap server dinyalakan.">Data siswa sintetis</span>
        </header>
        <main class="panes ${cls || ''}">${panes}</main>
      </div>
    </div>`;
  }

  /* ── Beranda ────────────────────────────────────────── */
  function viewBeranda() {
    const entry = (title, text, label, href) => html`<md-outlined-card class="entry">
      <h2 class="md-typescale-title-medium">${title}</h2><p>${text}</p>
      <div class="actions"><md-filled-tonal-button href=${href}>${label}</md-filled-tonal-button></div>
    </md-outlined-card>`;
    return shell('', 'Beranda', html`<section class="pane">
      ${head('Pilih peran', 'Demo perkiraan penguasaan matematika per skill. Semua siswa di sini sintetis dan dibuat ulang tiap server dinyalakan.')}
      <div class="entries">
        ${entry('Guru', 'Lihat siapa perlu mengulang skill apa di satu kelas.', 'Buka dasbor kelas', '#/kelas')}
        ${entry('Siswa', 'Lihat skill yang disarankan diulang, lalu berlatih.', 'Pilih siswa', '#/siswa')}
        ${entry('Tentang model', 'Metrik uji, cara membaca angka, dan keterbatasan.', 'Buka kartu model', '#/model')}
      </div>
    </section>`);
  }

  /* ── Guru: kelas dan rincian siswa ──────────────────── */
  function skillItems(skills, empty) {
    if (!skills.length) return html`<p class="empty">${empty}</p>`;
    return html`<md-list>${skills.map((k) => html`<md-list-item>
      <div slot="headline">${skillName(k)}</div>
      <div slot="supporting-text">${facts(k)}</div>
      <div slot="trailing-supporting-text">${pct(at(k, 0))}</div>
    </md-list-item>`)}</md-list>`;
  }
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
        <div slot="headline">${item.correct ? 'Benar' : 'Salah'} · soal ${item.problem_id}</div>
        <div slot="supporting-text">Skill ${item.skill_ids.map((id) => '#' + id).join(', ')}${item.hint_count ? ' · ' + item.hint_count + ' bantuan' : ''}</div>
        <div slot="trailing-supporting-text">${ago(item.end_time)}</div>
      </md-list-item>`)}</md-list>
      ${hst.error ? html`<p class="empty" role="alert">${hst.error.title}</p>` : nothing}
      ${hst.pending ? waiting() : hst.more ? html`<div class="actions"><md-text-button @click=${more}>${hst.error ? 'Coba lagi' : 'Muat lagi'}</md-text-button></div>` : nothing}`;
  }
  function studentDetail(studentId) {
    const base = '/v1/students/' + studentId;
    const summary = load(base), mastery = load(base + '/mastery'), recs = load(base + '/review-recommendations?limit=200');
    const blocked = gate([summary, mastery, recs], '#/kelas', 'Kembali ke kelas');
    if (blocked) return html`<section class="pane pane--detail">${head('Rincian siswa', '', '#/kelas')}${blocked}</section>`;
    const s = summary.data, review = new Set(recs.data.items.map((r) => r.skill.skill_id));
    const shown = mastery.data.skills.filter((k) => !ui.elemen || k.elemen === ui.elemen);
    const practiced = shown.filter((k) => k.basis === 'practiced').sort((a, b) => at(a, 0) - at(b, 0));
    const groups = [practiced.filter((k) => review.has(k.skill_id)), practiced.filter((k) => !review.has(k.skill_id)), shown.filter((k) => k.basis !== 'practiced')];
    const tabs = ['Diulang (' + groups[0].length + ')', 'Dilatih (' + groups[1].length + ')', 'Belum (' + groups[2].length + ')', 'Riwayat'];
    const empties = ['Tidak ada skill di bawah ambang ' + pct(recs.data.rule.below) + '.', 'Tidak ada.', 'Tidak ada.'];
    const pick = (name) => (e) => { ui.elemen = e.currentTarget.selected ? name : ''; draw(); };
    return html`<section class="pane pane--detail">
      ${head(s.display_name, `${s.student_id} · perkiraan rata-rata ${pct(s.mean_mastery)} · benar ${s.n_correct}/${s.n_interactions} · aktif ${ago(s.last_interaction_at)}`, '#/kelas')}
      <md-chip-set aria-label="Saring elemen Fase D">${s.mastery_by_elemen.map((e) => html`
        <md-filter-chip label=${e.elemen} .selected=${ui.elemen === e.elemen} @click=${pick(e.elemen)}></md-filter-chip>`)}</md-chip-set>
      <md-tabs .activeTabIndex=${ui.tab} @change=${(e) => { ui.tab = e.target.activeTabIndex; draw(); }}>
        ${tabs.map((label) => html`<md-secondary-tab>${label}</md-secondary-tab>`)}
      </md-tabs>
      <div class="scroll">${ui.tab === 3 ? historyItems(studentId) : skillItems(groups[ui.tab], empties[ui.tab])}</div>
    </section>`;
  }
  function viewKelas(studentId) {
    const roster = load('/v1/classes/' + CLASS_ID + '/students?sort=' + encodeURIComponent(SORTS[ui.sort][0]));
    if (roster.data) ui.roster = roster.data; // pertahankan tabel lama saat urutan diganti
    const blocked = ui.roster ? null : gate([roster]);
    const students = (ui.roster ? ui.roster.items : []).filter((s) => s.display_name.toLowerCase().includes(ui.query.toLowerCase()));
    const elemen = students.length ? students[0].mastery_by_elemen.map((e) => e.elemen) : [];
    const list = html`<section class="pane pane--list">
      ${head('Peta kelas: siswa × elemen Fase D', 'Perkiraan peluang benar sekarang, dirata-rata atas skill yang pernah dilatih. Angka kecil adalah jumlah skill yang dilatih. Pilih siswa untuk rinciannya.')}
      <div class="controls">
        <md-outlined-text-field label="Cari siswa" type="search" .value=${ui.query} @input=${(e) => { ui.query = e.target.value; draw(); }}>${icon('search', 'leading-icon')}</md-outlined-text-field>
        <md-outlined-select label="Urutkan" @change=${(e) => { ui.sort = Number(e.target.value); draw(); }}>
          ${SORTS.map((sort, i) => html`<md-select-option value=${i} ?selected=${i === ui.sort}><div slot="headline">${sort[1]}</div></md-select-option>`)}
        </md-outlined-select>
      </div>
      ${blocked || (students.length ? html`<div class="scroll"><table class="table table--grid">
        <thead><tr><th scope="col">Siswa</th>${elemen.map((name) => html`<th scope="col" class="num">${name}</th>`)}<th scope="col" class="num">Rata-rata</th></tr></thead>
        <tbody>${students.map((s) => html`<tr class=${s.student_id === studentId ? 'is-selected' : ''} @click=${() => { location.hash = '#/kelas/' + s.student_id; }}>
          <th scope="row"><a href="#/kelas/${s.student_id}" aria-current=${s.student_id === studentId ? 'true' : nothing}>${s.display_name}</a></th>
          ${s.mastery_by_elemen.map((e) => html`<td class="num">${pct(e.mean_mastery)}<small>${e.n_skills_practiced} skill</small>${meter(e.mean_mastery)}</td>`)}
          <td class="num">${pct(s.mean_mastery)}<small>${s.n_review_skills} diulang</small>${meter(s.mean_mastery)}</td>
        </tr>`)}</tbody>
      </table></div>` : html`<p class="empty">Tidak ada siswa yang cocok.</p>`)}
    </section>`;
    return shell('kelas', 'Guru', studentId ? [list, studentDetail(studentId)] : list, studentId ? 'has-detail' : '');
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
        ? html`<md-filled-tonal-button @click=${() => set(7, 0.5)}>Kembali ke 7 hari, 50%</md-filled-tonal-button>`
        : html`<md-filled-tonal-button @click=${() => { recs.error = null; draw(); }}>Coba lagi</md-filled-tonal-button>`, true);
    } else if (!recs.data) {
      content = waiting();
    } else if (!recs.data.items.length) {
      content = notice('Tidak ada yang perlu diulang', 'Tidak ada skill yang pernah dilatih dengan perkiraan di bawah ' + pct(below) + ' pada horizon ini.');
    } else {
      const items = recs.data.items;
      content = html`<p class="count md-typescale-label-large">${recs.data.n_total} pasangan siswa–skill${recs.data.n_total > items.length ? ', ditampilkan ' + items.length + ' terendah' : ''}</p>
        <div class="scroll"><table class="table">
          <thead><tr><th scope="col">Siswa</th><th scope="col">Skill (kode CCSS)</th><th scope="col" class="num">Sekarang</th>
            ${days ? html`<th scope="col" class="num">${days} hari</th>` : nothing}<th scope="col" class="num">Benar/latihan</th><th scope="col" class="num">Terakhir dilatih</th></tr></thead>
          <tbody>${items.map((r) => html`<tr>
            <th scope="row"><a href="#/kelas/${r.student_id}">${r.display_name}</a></th>
            <td>${skillName(r.skill)}<small>${r.skill.elemen}</small></td><td class="num">${pct(at(r.skill, 0))}</td>
            ${days ? html`<td class="num">${pct(at(r.skill, 1))}</td>` : nothing}
            <td class="num">${r.skill.n_correct}/${r.skill.n_practice}</td><td class="num">${ago(r.skill.last_practiced_at)}</td>
          </tr>`)}</tbody>
        </table></div>`;
    }
    return shell('ulang', 'Guru', html`<section class="pane">
      ${head('Siapa perlu mengulang apa', 'Skill yang pernah dilatih dan perkiraannya di bawah ambang, dari yang terendah. Ambang ini asumsi, bukan hasil validasi; baca bersama jumlah latihan dan jumlah benar.')}
      <div class="controls">
        <md-outlined-select label="Perkiraan pada" @change=${(e) => set(e.target.value, below)}>
          ${withCurrent([0, 1, 3, 7, 14], days).map((d) => html`<md-select-option value=${d} ?selected=${d === days}><div slot="headline">${horizonLabel(d)}</div></md-select-option>`)}
        </md-outlined-select>
        <md-outlined-select label="Ambang" @change=${(e) => set(days, e.target.value)}>
          ${withCurrent([0.4, 0.5, 0.6, 0.7], below).map((b) => html`<md-select-option value=${b} ?selected=${b === below}><div slot="headline">Di bawah ${pct(b)}</div></md-select-option>`)}
        </md-outlined-select>
      </div>
      ${content}
    </section>`);
  }

  /* ── Siswa ──────────────────────────────────────────── */
  function viewPilihSiswa() {
    const roster = load('/v1/classes/' + CLASS_ID + '/students?sort=display_name');
    return shell('siswa', 'Siswa', html`<section class="pane pane--narrow">
      ${head('Pilih nama samaran', 'Demo ini tanpa login. Pilih salah satu siswa sintetis untuk melihat skill yang disarankan diulang.')}
      ${gate([roster]) || html`<div class="scroll"><md-list>${roster.data.items.map((s) => html`
        <md-list-item type="link" href="#/siswa/${s.student_id}">
          <div slot="headline">${s.display_name}</div><div slot="supporting-text">${s.student_id}</div>
          <div slot="trailing-supporting-text">${s.n_review_skills} diulang</div>
        </md-list-item>`)}</md-list></div>`}
    </section>`);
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
        (result) => { Object.assign(p, { phase: 'feedback', result }); refresh('/v1/students/' + studentId); refresh('/v1/classes/'); },
        (error) => { p.sendError = error; }).finally(() => { p.sending = false; draw(); });
    };
    const fact = (label, value) => html`<div><dt class="md-typescale-label-medium">${label}</dt><dd class="md-typescale-title-large">${value}</dd></div>`;
    const header = html`${head(skillName(skill), skill.elemen, '#/siswa/' + studentId)}
      <dl class="facts">
        ${p.before === undefined ? fact('Perkiraan sekarang', pct(at(skill, 0))) : fact('Perkiraan sebelum → sesudah', pct(p.before) + ' → ' + pct(at(skill, 0)))}
        ${fact('Perkiraan 7 hari', pct(at(skill, 1)))}${fact('Benar/latihan', skill.n_correct + '/' + skill.n_practice)}${fact('Terakhir dilatih', ago(skill.last_practiced_at))}
      </dl>`;
    if (p.phase === 'idle') {
      return html`${header}<div class="actions"><md-filled-button ?disabled=${!practiceItems} @click=${serve}>Mulai latihan</md-filled-button></div>
        ${practiceItems ? nothing : html`<p class="empty">Tidak ada soal latihan untuk skill ini di server.</p>`}`;
    }
    if (p.phase === 'loading') return html`${header}${waiting()}`;
    if (p.phase === 'error') {
      return html`${header}${notice(p.error.title, p.error.detail, p.error.status === 0 ? html`<md-filled-tonal-button @click=${serve}>Coba lagi</md-filled-tonal-button>` : null, true)}`;
    }
    const done = p.phase === 'feedback', r = p.result;
    /* body_html dan opsi sudah dibersihkan server (daftar tag yang diizinkan, tanpa atribut). */
    return html`${header}
      <md-outlined-card class="question">
        ${p.item.repeated ? html`<p class="sub">Semua soal skill ini sudah pernah dijawab; soal diulang.</p>` : nothing}
        <div class="question__body md-typescale-body-large">${unsafeHTML(p.item.body_html)}</div>
        <div role="radiogroup" aria-label="Pilihan jawaban">${p.item.options.map((option, i) => html`
          <label class="option ${done && i === r.correct_option ? 'is-correct' : ''}">
            <md-radio name="opsi" value=${i} .checked=${p.choice === i} ?disabled=${done} @change=${() => { p.choice = i; draw(); }}></md-radio>
            <span class="md-typescale-body-large">${unsafeHTML(option)}</span>
            ${done && i === r.correct_option ? html`<span class="option__mark md-typescale-label-large">Jawaban benar</span>` : done && i === r.selected_option ? html`<span class="option__mark md-typescale-label-large">Pilihanmu</span>` : nothing}
          </label>`)}</div>
        ${done ? html`<p class="verdict ${r.correct ? 'verdict--good' : 'verdict--bad'} md-typescale-title-medium" role="status">${icon(r.correct ? 'check_circle' : 'cancel')}${r.correct ? 'Benar' : 'Belum benar'} · jawaban tercatat</p>` : nothing}
        ${p.sendError ? html`<p class="verdict verdict--bad" role="alert">${icon('error')}${p.sendError.title}. Pilihanmu belum hilang; kirim lagi.</p>` : nothing}
        <div class="actions">${done
          ? html`<md-filled-button @click=${serve}>Soal berikutnya</md-filled-button><md-outlined-button @click=${() => { ui.practice = { phase: 'idle', before: p.before }; draw(); }}>Selesai</md-outlined-button>`
          : html`<md-filled-button ?disabled=${p.choice === null || p.sending} @click=${submit}>Kirim jawaban</md-filled-button><md-text-button ?disabled=${p.sending} @click=${serve}>Lewati</md-text-button>`}</div>
        <p class="caption md-typescale-body-small">${p.item.attribution}</p>
      </md-outlined-card>`;
  }
  function viewSiswa(studentId, skillId) {
    const base = '/v1/students/' + studentId;
    const summary = load(base), mastery = load(base + '/mastery?practiced_only=true'), recs = load(base + '/review-recommendations?limit=200'), catalog = load('/v1/skills');
    const blocked = gate([summary, mastery, recs, catalog], '#/siswa', 'Pilih siswa lain');
    if (blocked) return shell('siswa', 'Siswa', html`<section class="pane">${head('Siswa', '', '#/siswa')}${blocked}</section>`);
    const s = summary.data, review = new Set(recs.data.items.map((r) => r.skill.skill_id));
    const skills = mastery.data.skills.filter((k) => k.basis === 'practiced').sort((a, b) => at(a, 0) - at(b, 0));
    const groups = [['Disarankan diulang', skills.filter((k) => review.has(k.skill_id)), 'Tidak ada skill di bawah ambang ' + pct(recs.data.rule.below) + '.'],
      ['Pernah dilatih', skills.filter((k) => !review.has(k.skill_id)), 'Tidak ada.']];
    const chosen = skills.find((k) => String(k.skill_id) === skillId);
    const list = html`<section class="pane pane--list pane--fixed">
      ${head(s.display_name, `Perkiraan rata-rata ${pct(s.mean_mastery)} · benar ${s.n_correct}/${s.n_interactions} · aktif ${ago(s.last_interaction_at)}`, '#/siswa')}
      <div class="scroll">${groups.map(([title, members, empty]) => html`
        <h2 class="section md-typescale-title-small">${title} (${members.length})</h2>
        ${members.length ? html`<md-list>${members.map((k) => html`
          <md-list-item type="link" href="#/siswa/${studentId}/${k.skill_id}" class=${chosen === k ? 'is-selected' : ''} aria-current=${chosen === k ? 'true' : nothing}>
            <div slot="headline">${skillName(k)}</div>
            <div slot="supporting-text">Benar ${k.n_correct}/${k.n_practice} · ${ago(k.last_practiced_at)}</div>
            <div slot="trailing-supporting-text">${pct(at(k, 0))}</div>
          </md-list-item>`)}</md-list>` : html`<p class="empty">${empty}</p>`}`)}</div>
    </section>`;
    const practiceItems = (catalog.data.items.find((k) => chosen && k.skill_id === chosen.skill_id) || {}).practice_items;
    const detail = html`<section class="pane pane--detail pane--wide">${chosen ? practice(studentId, chosen, practiceItems)
      : skillId ? notice('Skill tidak ditemukan', 'Skill ini belum pernah kamu latih, jadi belum ada di daftar.', html`<md-text-button href="#/siswa/${studentId}">Kembali</md-text-button>`)
      : html`${head('Pilih skill untuk berlatih', 'Persen di tiap skill adalah perkiraan peluang menjawab benar pada percobaan pertama, bukan nilai. Baca bersama jumlah benar dan kapan terakhir dilatih.')}`}
    </section>`;
    return shell('siswa', 'Siswa', [list, detail], skillId ? 'has-detail split' : 'split');
  }

  /* ── Tentang model ──────────────────────────────────── */
  function viewModel() {
    const card = load('/v1/model'), blocked = gate([card]);
    if (blocked) return shell('model', 'Tentang model', html`<section class="pane">${head('Tentang model')}${blocked}</section>`);
    const m = card.data;
    const number = (key, value) => (value === undefined ? '—' : key === 'n' ? Math.round(value).toLocaleString('id-ID') : value.toFixed(3).replace('.', ','));
    const splits = SPLITS.filter(([key]) => m.metrics[key]);
    const fact = (label, value) => html`<div><dt class="md-typescale-label-medium">${label}</dt><dd class="md-typescale-title-medium">${value}</dd></div>`;
    return shell('model', 'Tentang model', html`<section class="pane"><div class="scroll scroll--page">
      ${head(m.name, m.target + '. Horizon paling jauh ' + m.max_horizon_days + ' hari.')}
      <dl class="facts">
        ${fact('Dibuat', new Date(m.created_at).toLocaleDateString('id-ID', { dateStyle: 'long' }))}${fact('Skill', m.n_skills)}
        ${fact('Soal', m.n_items.toLocaleString('id-ID'))}${fact('Sidik sha256', m.sha256.slice(0, 12))}
      </dl>
      <h2 class="md-typescale-title-medium">Kinerja pada data uji</h2>
      <p class="sub">Siswa di data uji tidak pernah dilihat saat pelatihan. Kolom kedua berisi siswa yang mulai setelah periode data latih.</p>
      ${splits.length ? html`<table class="table table--narrow">
        <thead><tr><th scope="col">Metrik</th>${splits.map(([, label]) => html`<th scope="col" class="num">${label}</th>`)}</tr></thead>
        <tbody>${METRICS.map(([key, label]) => html`<tr><th scope="row">${label}</th>${splits.map(([split]) => html`<td class="num">${number(key, m.metrics[split][key])}</td>`)}</tr>`)}</tbody>
      </table>` : notice('Metrik tidak tersedia', 'Manifest model ini tidak memuat metrik uji.')}
      <h2 class="md-typescale-title-medium">Cara membaca angka</h2>
      <ul class="prose">
        <li>Perkiraan adalah peluang menjawab benar pada percobaan pertama tanpa bantuan, dirata-rata atas soal skill itu.</li>
        <li>Selalu baca bersama jumlah latihan, jumlah benar, dan kapan terakhir dilatih.</li>
        <li>Skill yang belum pernah dilatih hanya punya perkiraan awal; skill tanpa soal yang dikenal model tidak punya perkiraan.</li>
      </ul>
      <h2 class="md-typescale-title-medium">Keterbatasan</h2>
      <ul class="prose">${m.limitations.map((text) => html`<li>${text}</li>`)}</ul>
      <h2 class="md-typescale-title-medium">Data</h2>
      <p class="sub">Model dilatih pada FoundationalASSIST (arXiv:2602.00070, CC BY-NC 4.0). Siswa di demo ini sintetis.</p>
    </div></section>`);
  }

  /* ── Akar ───────────────────────────────────────────── */
  function app() {
    const { parts, query } = route(), key = parts.join('/');
    if (key !== ui.key) Object.assign(ui, { key, elemen: '', tab: 0, history: null, practice: null });
    const health = load('/v1/health'), down = gate([health]);
    if (down) return shell('', 'Beranda', html`<section class="pane">${down}</section>`);
    if (parts[0] === 'kelas') return viewKelas(parts[1]);
    if (parts[0] === 'ulang') return viewUlang(query);
    if (parts[0] === 'siswa') return parts[1] ? viewSiswa(parts[1], parts[2]) : viewPilihSiswa();
    if (parts[0] === 'model') return viewModel();
    if (parts.length) return shell('', 'Beranda', html`<section class="pane">${notice('Halaman tidak ditemukan', 'Alamat ini tidak dikenal.', html`<md-text-button href="#/">Ke beranda</md-text-button>`)}</section>`);
    return viewBeranda();
  }
  window.addEventListener('hashchange', draw);
  draw();
})();
