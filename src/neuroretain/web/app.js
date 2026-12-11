/* Demo web neuroretain: templat Lit di atas token Material Design 3, tanpa langkah build.
   Tiap layar menjawab satu pertanyaan; rincian dibuka atas permintaan. */
(() => {
  'use strict';
  const { html, nothing, render, unsafeHTML, unsafeSVG, icons } = window.M3;
  const FIRST = 5;
  const RAPID = 'Jawabanmu sangat cepat, jadi dicatat tetapi tidak dihitung ke perkiraan. Baca soalnya dulu, ya.'; // jumlah baris sebelum "Tampilkan semua"
  const LEVEL = { review: ['replay', 'Perlu diulang'], ok: ['check', 'Cukup'], insufficient: ['hourglass_empty', 'Data belum cukup'] };
  const ERRORS = { 0: 'Server tidak bisa dihubungi', 403: 'Hanya bisa dibuka di komputer ini', 404: 'Halaman ini tidak ada', 409: 'Soal sudah berganti' };

  /* ── Format Indonesia ───────────────────────────────── */
  const percent = new Intl.NumberFormat('id-ID', { style: 'percent', maximumFractionDigits: 0 });
  const number = new Intl.NumberFormat('id-ID');
  const metric = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
  const relative = new Intl.RelativeTimeFormat('id-ID', { numeric: 'auto' });
  const longDate = new Intl.DateTimeFormat('id-ID', { dateStyle: 'long' });
  const pct = (value) => percent.format(Math.floor(value * 100 + 1e-9) / 100); // dibulatkan ke bawah: 49,6% tidak tampil sebagai 50%
  function ago(iso) {
    const seconds = (new Date(iso).getTime() - Date.now()) / 1000;
    for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]]) {
      if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
    }
    return 'baru saja';
  }
  const score = (k) => 'benar ' + k.n_correct + ' dari ' + k.n_practice;

  /* ── Data: satu entri per path; entri basi tetap tampil sampai gantinya tiba. ── */
  function api(path, options) {
    return fetch(path, options).then((res) => res.json().catch(() => ({})).then((body) => {
      if (res.ok) return body;
      throw { status: res.status, title: ERRORS[res.status] || 'Terjadi gangguan di server', detail: res.status === 403 && typeof body.detail === 'string' ? body.detail : '' };
    }), () => {
      throw { status: 0, title: ERRORS[0], detail: 'Periksa apakah server demo masih berjalan, lalu muat ulang.' };
    });
  }
  const cache = new Map();
  function load(path) {
    let e = cache.get(path);
    if (!e) cache.set(path, e = {});
    if (!e.pending && (e.stale || (e.data === undefined && !e.error))) {
      e.pending = true;
      e.stale = false;
      api(path).then((data) => { e.data = data; e.error = null; }, (error) => { e.error = error; }).finally(() => { e.pending = false; draw(); });
    }
    return e;
  }
  const refresh = (prefix) => cache.forEach((e, path) => { if (path.startsWith(prefix)) e.stale = true; });
  /* Tulisan: kirim JSON, tandai semua data basi, lalu gambar ulang. Gagal diumumkan. */
  const write = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    .then((result) => { refresh('/v1/'); return result; }, (error) => { announce(error.title + '. Coba lagi.'); throw error; })
    .finally(draw);

  /* ── Keadaan layar ──────────────────────────────────── */
  const ui = { key: null, started: false, query: '', all: false, open: new Set(), practice: null, done: null, focus: null };
  const kept = new Map(); // keadaan daftar per rute, supaya kembali dari rincian tidak mengulang dari awal
  let queued = false;
  function draw() {
    if (queued) return;
    queued = true;
    queueMicrotask(() => { queued = false; paint(); });
  }
  const announce = (text) => { document.getElementById('status').textContent = text; };

  /* ── Bagian bersama ─────────────────────────────────── */
  const icon = (name) => html`<md-icon aria-hidden="true">${unsafeSVG(icons[name])}</md-icon>`;
  const status = (level) => html`<span class="status status--${level}">${icon(LEVEL[level][0])}${LEVEL[level][1]}</span>`;
  const loading = (what) => html`<div class="loading" role="status"><md-linear-progress indeterminate aria-label="Memuat ${what}"></md-linear-progress><p>Memuat ${what}…</p></div>`;
  const problem = (error, action) => html`<div class="notice notice--error" role="alert"><p class="verdict">${icon('error')}${error.title}</p>
    ${error.detail ? html`<p>${error.detail}</p>` : nothing}${action ? html`<div class="actions">${action}</div>` : nothing}</div>`;
  /* Mengembalikan templat memuat atau galat bila ada entri yang belum siap; null bila semua siap. */
  function gate(entries, what) {
    const failed = entries.find((e) => e.error && e.data === undefined);
    if (!failed) return entries.every((e) => e.data !== undefined) ? null : loading(what);
    const retry = () => { entries.forEach((e) => { e.error = null; }); draw(); };
    return problem(failed.error, failed.error.status === 404 ? html`<md-filled-button href="#/">Ke halaman awal</md-filled-button>` : html`<md-filled-button @click=${retry}>Coba lagi</md-filled-button>`);
  }
  function fold(title, count, content) {
    return html`<details class="fold"><summary><h2>${title} (${count})</h2>${icon('chevron_right')}</summary>${content}</details>`;
  }
  /* Baris skill: nama dulu, fakta mentah di bawahnya. Persentase hanya untuk guru; label status
     hanya di daftar campuran, karena di daftar lain judul bagiannya sudah menyebut statusnya. */
  function skillRow(k, { href, teacher, mixed } = {}) {
    const sub = teacher ? k.elemen + ' (' + k.node_code + '), ' + score(k) + ', terakhir ' + ago(k.last_practiced_at) : k.elemen + ', ' + score(k);
    const body = html`<span class="row__main"><span class="row__title" lang="en">${k.title}</span><span class="row__sub">${sub}</span></span>
      ${teacher || mixed ? html`<span class="row__end">${mixed ? status(k.level) : nothing}${teacher ? html`<span>perkiraan ${pct(k.mastery)}</span>` : nothing}</span>` : nothing}`;
    return href ? html`<li><a class="row" href=${href}>${body}${icon('chevron_right')}</a></li>` : html`<li class="row">${body}</li>`;
  }

  /* ── Masuk: pilih peran satu kali ───────────────────── */
  function viewEnter() {
    return {
      title: 'Siapa perlu mengulang apa?',
      body: html`<p class="lead">Dari riwayat jawaban, model memperkirakan skill matematika mana yang belum dikuasai tiap siswa. Semua siswa di demo ini rekaan.</p>
        <nav class="choices" aria-label="Pilih peran">
          <a class="choice" href="#/guru">${icon('groups')}<span class="row__main"><span class="row__title">Saya guru</span><span class="row__sub">Lihat skill yang perlu diulang kelas dan tiap siswa</span></span>${icon('chevron_right')}</a>
          <a class="choice" href="#/siswa">${icon('school')}<span class="row__main"><span class="row__title">Saya siswa</span><span class="row__sub">Pilih nama, lalu berlatih skill yang disarankan</span></span>${icon('chevron_right')}</a>
        </nav>`,
    };
  }

  /* ── Guru: skill yang perlu diulang bersama ─────────── */
  function viewTeacher() {
    const review = load('/v1/review'), roster = load('/v1/students');
    const blocked = gate([review, roster], 'daftar skill');
    if (blocked) return { role: 'guru', tab: 'guru', title: 'Perlu diulang', body: blocked };
    const groups = new Map();
    for (const item of review.data.items) {
      const group = groups.get(item.skill.skill_id) || { skill: item.skill, students: [] };
      group.students.push(item);
      groups.set(item.skill.skill_id, group);
    }
    const all = [...groups.values()].sort((a, b) => b.students.length - a.students.length || a.skill.title.localeCompare(b.skill.title));
    const total = roster.data.items.length, rule = review.data.rule;
    const need = Math.max(1, Math.ceil(rule.escalate_share * total - 1e-9)); // siswa minimum agar skill naik ke guru
    const shared = all.filter((g) => g.students.length >= need);
    const shown = ui.all ? shared : shared.slice(0, FIRST);
    const decided = new Map(review.data.decisions.map((d) => [d.skill_id, d]));
    const held = roster.data.items.filter((s) => s.guard === 'hold');
    const toggle = (id) => (e) => { if (e.target.open) ui.open.add(id); else ui.open.delete(id); };
    const decide = (skill, decision) => () => write('/v1/decisions', 'POST', { skill_id: skill.skill_id, decision })
      .then(() => announce(decision === 'review' ? 'Dicatat: diulang di kelas.' : 'Dicatat: tidak perlu diulang.'), () => {});
    const verdict = (d) => html`<p class="caption">Keputusan Anda: ${d.decision === 'review' ? 'diulang di kelas' : 'tidak perlu diulang'}, ${ago(d.decided_at)}.</p>`;
    const group = (g) => html`<li><details class="group" ?open=${ui.open.has(g.skill.skill_id)} @toggle=${toggle(g.skill.skill_id)}>
      <summary class="row"><span class="row__main"><span class="row__title" lang="en">${g.skill.title}</span><span class="row__sub">${g.skill.elemen} (${g.skill.node_code})${decided.has(g.skill.skill_id) ? (decided.get(g.skill.skill_id).decision === 'review' ? ', akan diulang' : ', tidak diulang') : ''}</span></span>
        <span class="count"><span class="meter" style="--v:${g.students.length / total}" aria-hidden="true"><i></i></span>${g.students.length} dari ${total} siswa</span>${icon('chevron_right')}</summary>
      <ul class="list">${g.students.map((s) => html`<li><a class="row" href="#/guru/siswa/${s.student_id}">
        <span class="row__main"><span class="row__title">${s.display_name}</span><span class="row__sub">${score(s.skill)}, terakhir ${ago(s.skill.last_practiced_at)}</span></span><span class="row__end">perkiraan ${pct(s.skill.mastery)}</span>${icon('chevron_right')}</a></li>`)}</ul>
      <div class="decide">${decided.has(g.skill.skill_id) ? verdict(decided.get(g.skill.skill_id)) : nothing}
        <div class="actions"><md-outlined-button @click=${decide(g.skill, 'review')}>Ulang di kelas (5 menit)</md-outlined-button><md-text-button @click=${decide(g.skill, 'skip')}>Tidak perlu</md-text-button></div></div>
    </details></li>`;
    const toggleOffers = () => write('/v1/settings', 'PUT', { invitations: !review.data.invitations })
      .then((s) => announce(s.invitations ? 'Ajakan otomatis aktif lagi.' : 'Ajakan otomatis dihentikan.'), () => {});
    return {
      role: 'guru', tab: 'guru',
      title: shared.length ? shared.length + ' skill perlu diulang bersama' : 'Belum ada skill yang perlu diulang bersama',
      body: html`<p class="lead">${shared.length
        ? 'Tiap skill di bawah perlu diulang oleh sekurangnya ' + pct(rule.escalate_share) + ' kelas (' + need + ' siswa), dari yang paling banyak. Buka satu skill untuk melihat siswanya dan memutuskan.'
        : 'Tidak ada skill yang perlu diulang oleh ' + pct(rule.escalate_share) + ' kelas (' + need + ' siswa) atau lebih.'}</p>
        ${shared.length ? html`<ol class="list">${shown.map(group)}</ol>` : nothing}
        ${shared.length > shown.length ? html`<div class="actions"><md-outlined-button @click=${() => { ui.all = true; ui.focus = '.list > li:nth-child(' + (FIRST + 1) + ') summary'; draw(); }}>Tampilkan semua ${shared.length} skill</md-outlined-button></div>` : nothing}
        ${all.length > shared.length ? html`<p class="lead">${all.length - shared.length} skill lain perlu diulang oleh lebih sedikit siswa; ajakan latihan pribadi sudah menanganinya. <a href="#/guru/siswa">Lihat per siswa</a>.</p>` : nothing}
        ${held.length ? html`<section><h2>Ajakan dijeda (${held.length})</h2>
          <p class="lead">Jawaban terakhir siswa ini sangat cepat atau ajakannya dibiarkan lewat, jadi ajakan otomatis berhenti sementara. Sapa secara pribadi.</p>
          <ul class="list">${held.map((s) => html`<li><a class="row" href="#/guru/siswa/${s.student_id}"><span class="row__main"><span class="row__title">${s.display_name}</span></span>${icon('chevron_right')}</a></li>`)}</ul></section>` : nothing}
        <section><h2>Ajakan latihan otomatis</h2>
          <p class="lead">${review.data.invitations
            ? 'Aktif. Tiap siswa mendapat paling banyak satu ajakan per hari dan tiga per minggu.'
            : 'Dihentikan. Siswa tidak menerima ajakan, tetapi tetap bisa berlatih skill pilihannya sendiri.'}</p>
          <div class="actions">${review.data.invitations
            ? html`<md-outlined-button @click=${toggleOffers}>Hentikan ajakan otomatis</md-outlined-button>`
            : html`<md-filled-button @click=${toggleOffers}>Aktifkan lagi</md-filled-button>`}</div></section>
        <details class="fold"><summary><h2>Cara daftar ini dibuat</h2>${icon('chevron_right')}</summary>
          <p class="lead">Model memperkirakan peluang tiap siswa menjawab benar pada tiap skill. Sebuah skill ditandai perlu diulang bila siswa sudah menjawab sekurangnya ${rule.min_practice} soalnya dan perkiraannya di bawah ${pct(rule.below)}. Skill naik ke daftar ini bila perlu diulang oleh sekurangnya ${pct(rule.escalate_share)} kelas. Batas-batas itu asumsi, bukan hasil pengujian, jadi daftar ini saran. Keputusan mengulang tetap pada guru dan dicatat.</p>
        </details>`,
    };
  }

  /* ── Guru: daftar siswa dan satu siswa ──────────────── */
  function viewRoster() {
    const roster = load('/v1/students'), blocked = gate([roster], 'daftar siswa');
    if (blocked) return { role: 'guru', tab: 'guru/siswa', title: 'Siswa', body: blocked };
    const query = ui.query.trim().toLowerCase();
    const students = roster.data.items.filter((s) => s.display_name.toLowerCase().includes(query))
      .sort((a, b) => b.n_review_skills - a.n_review_skills || a.display_name.localeCompare(b.display_name));
    const search = (e) => { ui.query = e.target.value; draw(); };
    announce(query ? students.length + ' siswa cocok dengan pencarian.' : '');
    return {
      role: 'guru', tab: 'guru/siswa', title: 'Siswa',
      body: html`<p class="lead">Diurutkan dari yang paling banyak skill perlu diulang.</p>
        <label class="field"><span class="sr-only">Cari siswa</span>${icon('search')}<input type="search" placeholder="Cari siswa" autocomplete="off" .value=${ui.query} @input=${search}></label>
        ${students.length ? html`<ul class="list">${students.map((s) => html`<li><a class="row" href="#/guru/siswa/${s.student_id}">
          <span class="row__main"><span class="row__title">${s.display_name}</span>
          <span class="row__sub">${s.n_review_skills ? s.n_review_skills + ' skill perlu diulang' : 'Tidak ada skill yang perlu diulang'}${s.guard === 'hold' ? ', ajakan dijeda' : ''}</span></span>${icon('chevron_right')}</a></li>`)}</ul>`
        : html`<p class="lead">Tidak ada siswa bernama "${ui.query}". Periksa ejaannya atau kosongkan pencarian.</p>`}`,
    };
  }
  function viewStudentForTeacher(studentId) {
    const student = load('/v1/students/' + studentId), blocked = gate([student], 'data siswa');
    const back = ['#/guru/siswa', 'Semua siswa'];
    if (blocked) return { role: 'guru', tab: 'guru/siswa', back, title: 'Siswa', body: blocked };
    const s = student.data, practiced = s.skills.filter((k) => k.basis === 'practiced').sort((a, b) => a.mastery - b.mastery);
    const of = (level) => practiced.filter((k) => k.level === level);
    const rows = (skills) => html`<ul class="list">${skills.map((k) => skillRow(k, { teacher: true }))}</ul>`;
    const titles = new Map(s.skills.map((k) => [k.skill_id, k.title]));
    const review = of('review'), ok = of('ok'), few = of('insufficient');
    return {
      role: 'guru', tab: 'guru/siswa', back, title: s.display_name,
      body: html`<p class="lead">${review.length} dari ${practiced.length} skill yang pernah dilatih perlu diulang. Menjawab benar ${number.format(s.n_correct)} dari ${number.format(s.n_interactions)} soal, terakhir aktif ${ago(s.last_interaction_at)}.${s.guard === 'hold' ? ' Ajakan otomatis untuk siswa ini sedang dijeda karena jawaban terakhirnya sangat cepat atau ajakannya dibiarkan lewat.' : ''}</p>
        <section><h2>Perlu diulang (${review.length})</h2>
          ${review.length ? rows(review) : html`<p class="lead">Tidak ada skill yang perlu diulang.</p>`}</section>
        ${ok.length ? fold('Cukup', ok.length, rows(ok)) : nothing}
        ${few.length ? fold('Data belum cukup', few.length, html`<p class="lead">Kurang dari ${s.min_practice} jawaban, jadi perkiraannya belum dipakai untuk saran.</p>${rows(few)}`) : nothing}
        ${fold('Jawaban terbaru', s.history.length, html`<ul class="list">${s.history.map((a) => html`<li class="row row--tight">
          ${icon(a.correct ? 'check_circle' : 'cancel')}<span class="row__main"><span class="row__title">${a.correct ? 'Benar' : 'Salah'}</span>
          <span class="row__sub">${a.skill_ids.map((id) => titles.get(id)).join('; ')}</span></span><span class="row__end">${ago(a.end_time)}</span></li>`)}</ul>`)}`,
    };
  }

  /* ── Siswa: pilih nama, satu langkah berikutnya, lalu latihan ── */
  function viewPickStudent() {
    const roster = load('/v1/students'), blocked = gate([roster], 'daftar nama');
    return {
      role: 'siswa', title: 'Pilih namamu',
      body: blocked || html`<p class="lead">Demo ini tanpa login. Semua nama adalah siswa rekaan.</p>
        <ul class="list">${roster.data.items.map((s) => html`<li><a class="row" href="#/siswa/${s.student_id}"><span class="row__main"><span class="row__title">${s.display_name}</span></span>${icon('chevron_right')}</a></li>`)}</ul>`,
    };
  }
  function viewStudent(studentId) {
    const student = load('/v1/students/' + studentId), blocked = gate([student], 'skill kamu');
    const back = ['#/siswa', 'Ganti nama'];
    if (blocked) return { role: 'siswa', back, title: 'Halo', body: blocked };
    const s = student.data, link = (k) => '#/siswa/' + studentId + '/' + k.skill_id;
    const practiced = s.skills.filter((k) => k.basis === 'practiced').sort((a, b) => a.mastery - b.mastery);
    const inv = s.invitation, invited = inv && s.skills.find((k) => k.skill_id === inv.skill_id);
    const others = practiced.filter((k) => k.practice_items && k.level === 'review' && k !== invited).slice(0, FIRST);
    const done = ui.done && ui.done.student_id === studentId && s.skills.find((k) => k.skill_id === ui.done.skill_id);
    const act = (action, said) => () => write('/v1/students/' + studentId + '/invitation', 'POST', { action }).then(() => announce(said), () => {});
    const own = 'Kamu tetap bisa berlatih skill pilihanmu di bawah.';
    const NOTE = {
      done: 'Kuis ajakan hari ini selesai. Ajakan berikutnya paling cepat besok. ' + own,
      postponed: 'Ajakan ditunda sampai besok, dan itu tidak dihitung sebagai mengabaikan. ' + own,
      off: 'Guru sedang menghentikan ajakan otomatis. ' + own,
      budget: 'Kamu sudah mendapat tiga ajakan minggu ini, batas supaya latihan tidak berlebihan. ' + own,
      none: 'Belum ada skill yang perlu diulang hari ini. ' + own,
    };
    let lead;
    if (s.invitation_status === 'offered' && invited) {
      const why = inv.reason === 'probe'
        ? 'Cek acak: skill ini sudah cukup kamu kuasai, dan sesekali dicek supaya perkiraannya tetap jujur.'
        : 'Terakhir kamu latih ' + ago(invited.last_practiced_at) + ', dan perkiraanmu di skill ini termasuk yang paling rendah.';
      lead = html`<div class="panel">
        <p class="label">Ajakan hari ini · ${inv.needed} soal, sekitar 2 menit</p>
        <h2 class="panel__title" lang="en">${invited.title}</h2>
        <p><strong>Mengapa sekarang?</strong> ${why}</p>
        ${inv.answered ? html`<p>${inv.answered} dari ${inv.needed} soal sudah dijawab.</p>` : nothing}
        <div class="actions"><md-filled-button href=${link(invited)}>${inv.answered ? 'Lanjutkan' : 'Mulai'}</md-filled-button>
          <md-text-button @click=${act('postpone', 'Ajakan ditunda sampai besok.')}>Nanti saja</md-text-button></div>
      </div>`;
    } else if (s.invitation_status === 'hold') {
      lead = html`<div class="notice"><p class="verdict">${icon('hourglass_empty')}Ajakan dijeda</p>
        <p>Beberapa jawaban terakhirmu sangat cepat, jadi ajakan otomatis berhenti sementara. ${own}</p>
        <div class="actions"><md-filled-button @click=${act('resume', 'Ajakan dimulai lagi.')}>Mulai lagi</md-filled-button></div></div>`;
    } else {
      lead = html`<p class="notice">${NOTE[s.invitation_status] || NOTE.none}</p>`;
    }
    return {
      role: 'siswa', back, title: 'Halo, ' + s.display_name,
      body: html`${done ? html`<p class="notice notice--done" role="status">${icon('check_circle')}<span>Latihan <span lang="en">${done.title}</span> tercatat.${done.mastery > ui.done.before ? ' Perkiraanmu di skill ini naik.' : ''}</span></p>` : nothing}
        ${lead}
        ${others.length ? html`<section><h2>Perlu diulang, pilih sendiri</h2><ul class="list">${others.map((k) => skillRow(k, { href: link(k) }))}</ul></section>` : nothing}
        ${fold('Semua skill yang pernah kamu latih', practiced.length, html`<ul class="list">${practiced.map((k) => skillRow(k, { href: k.practice_items ? link(k) : null, mixed: true }))}</ul>`)}`,
    };
  }
  function viewPractice(studentId, skillId) {
    const home = '#/siswa/' + studentId, student = load('/v1/students/' + studentId), blocked = gate([student], 'soal');
    const back = [home, 'Selesai berlatih'];
    if (blocked) return { role: 'siswa', back, title: 'Latihan', body: blocked };
    const skill = student.data.skills.find((k) => String(k.skill_id) === skillId);
    if (!skill) return { role: 'siswa', back, title: 'Skill tidak ditemukan', body: html`<p class="lead">Skill ini tidak ada di daftar. Kembali dan pilih skill lain.</p>` };
    const p = ui.practice || (ui.practice = { phase: 'new', before: skill.mastery });
    const inv = student.data.invitation && student.data.invitation.skill_id === skill.skill_id && student.data.invitation.status !== 'postponed' ? student.data.invitation : null;
    const url = '/v1/students/' + studentId + '/practice';
    const serve = (byUser) => {
      Object.assign(p, { phase: 'loading', choice: null, result: null, error: null, hint: false });
      announce('');
      api(url + '?skill_id=' + skill.skill_id).then((item) => { Object.assign(p, { phase: 'question', item }); if (byUser) ui.focus = '#soal'; },
        (error) => Object.assign(p, { phase: 'error', error })).finally(draw);
      draw();
    };
    const check = () => {
      if (p.choice === null) { p.hint = true; draw(); return; }
      if (p.sending) return;
      p.sending = true;
      api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ problem_id: p.item.problem_id, selected_option: p.choice }) }).then(
        (result) => {
          Object.assign(p, { phase: 'answered', result, error: null });
          ui.done = { student_id: studentId, skill_id: skill.skill_id, before: p.before };
          announce((result.correct ? 'Benar.' : 'Belum tepat. Jawaban yang benar sudah ditandai.') + (result.rapid ? ' ' + RAPID : ''));
          refresh('/v1/students');
          refresh('/v1/review');
        },
        (error) => { p.error = error; }).finally(() => { p.sending = false; draw(); });
    };
    if (p.phase === 'new') serve();
    let body;
    if (p.phase === 'error' && p.error.status === 404) body = problem({ title: 'Belum ada soal latihan untuk skill ini' }, html`<md-filled-button href=${home}>Pilih skill lain</md-filled-button>`);
    else if (p.phase === 'error') body = problem(p.error, html`<md-filled-button @click=${() => serve(true)}>Coba lagi</md-filled-button>`);
    else if (!p.item) body = loading('soal');
    else {
      const answered = p.phase === 'answered', busy = p.phase === 'loading' || p.sending, r = p.result;
      /* Isi soal dan opsi sudah dibersihkan server (daftar tag yang diizinkan, tanpa atribut). */
      body = html`<div class="question" id="soal" lang="en" tabindex="-1">${unsafeHTML(p.item.body_html)}</div>
        <div class="options" role="radiogroup" aria-labelledby="soal">${p.item.options.map((option, i) => html`
          <label class="option ${answered && i === r.correct_option ? 'is-correct' : ''}">
            <input type="radio" name="opsi" .checked=${p.choice === i} ?disabled=${answered} @change=${() => { p.choice = i; p.hint = false; draw(); }}>
            <span class="option__text" lang="en">${unsafeHTML(option)}</span>
            ${answered && i === r.correct_option ? html`<span class="option__mark">${icon('check_circle')}Jawaban benar</span>`
            : answered && i === r.selected_option ? html`<span class="option__mark">${icon('cancel')}Pilihanmu</span>` : nothing}
          </label>`)}</div>
        ${answered ? html`<p class="verdict">${icon(r.correct ? 'check_circle' : 'cancel')}${r.correct ? 'Benar.' : 'Belum tepat. Jawaban yang benar sudah ditandai.'}</p>` : nothing}
        ${answered && r.rapid ? html`<p class="notice">${RAPID}</p>` : nothing}
        ${inv ? html`<p class="caption">${inv.answered >= inv.needed ? 'Kuis ajakan hari ini selesai. Kamu boleh lanjut berlatih atau berhenti.' : 'Kuis ajakan: ' + inv.answered + ' dari ' + inv.needed + ' soal dijawab.'}</p>` : nothing}
        ${p.hint ? html`<p class="hint" role="alert">Pilih satu jawaban dulu.</p>` : nothing}
        ${p.error ? problem(p.error.status === 409 ? { title: p.error.title, detail: 'Soal ini sudah diganti di tab lain. Tekan Lewati untuk memuat soal baru.' } : p.error) : nothing}
        <div class="actions">
          <md-filled-button ?disabled=${busy} @click=${answered ? () => serve(true) : check}>${answered ? 'Soal berikutnya' : 'Periksa jawaban'}</md-filled-button>
          <md-text-button ?disabled=${busy} @click=${answered ? () => { location.hash = home; } : () => serve(true)}>${answered ? 'Selesai' : 'Lewati'}</md-text-button>
        </div>
        ${p.item.repeated ? html`<p class="caption">Semua soal skill ini sudah pernah kamu jawab, jadi soalnya diulang.</p>` : nothing}
        <p class="caption">${p.item.attribution}</p>`;
    }
    return { role: 'siswa', back, title: skill.title, lang: 'en', body: html`<p class="lead">${skill.elemen}</p>${body}` };
  }

  /* ── Tentang model ──────────────────────────────────── */
  function viewModel() {
    const card = load('/v1/model'), blocked = gate([card], 'kartu model');
    if (blocked) return { title: 'Tentang model', body: blocked };
    const m = card.data, columns = [['test', 'Siswa baru, masa yang sama'], ['test_future', 'Siswa baru, periode berikutnya']].filter(([key]) => m.metrics[key]);
    const rows = [['auc', 'ROC AUC (0,5 = menebak; 1 = sempurna)', metric], ['accuracy', 'Akurasi', percent], ['majority_accuracy', 'Akurasi bila selalu menebak benar', percent],
      ['ece', 'Rata-rata selisih peluang dari kenyataan', metric], ['n', 'Jumlah jawaban yang diuji', number]];
    return {
      title: 'Tentang model',
      body: html`<p class="lead">Model memperkirakan peluang seorang siswa menjawab benar pada percobaan pertama tanpa bantuan, per skill, dari riwayat jawabannya.</p>
        <dl class="facts"><div><dt>Model</dt><dd>${m.name}</dd></div><div><dt>Dibuat</dt><dd>${longDate.format(new Date(m.created_at))}</dd></div>
          <div><dt>Skill</dt><dd>${number.format(m.n_skills)}</dd></div><div><dt>Soal</dt><dd>${number.format(m.n_items)}</dd></div></dl>
        ${columns.length ? html`<section><h2>Kinerja pada data uji</h2><div class="table-wrap"><table>
          <caption>Siswa di data uji tidak pernah dilihat saat pelatihan.</caption>
          <thead><tr><th scope="col">Ukuran</th>${columns.map(([, label]) => html`<th scope="col" class="num">${label}</th>`)}</tr></thead>
          <tbody>${rows.map(([key, label, format]) => html`<tr><th scope="row">${label}</th>${columns.map(([split]) => html`<td class="num">${m.metrics[split][key] === undefined ? '' : format.format(m.metrics[split][key])}</td>`)}</tr>`)}</tbody>
        </table></div></section>` : nothing}
        <section><h2>Keterbatasan</h2><ul class="prose">${m.limitations.map((text) => html`<li>${text}</li>`)}</ul></section>
        <p class="caption">Dilatih pada FoundationalASSIST (arXiv:2602.00070), lisensi CC BY-NC 4.0.</p>`,
    };
  }

  /* ── Rute dan kerangka ──────────────────────────────── */
  function view(parts) {
    const [a, b, c] = parts;
    if (!a) return viewEnter();
    if (a === 'guru' && !b) return viewTeacher();
    if (a === 'guru' && b === 'siswa') return c ? viewStudentForTeacher(c) : viewRoster();
    if (a === 'siswa') return c ? viewPractice(b, c) : b ? viewStudent(b) : viewPickStudent();
    if (a === 'model') return viewModel();
    return { title: 'Halaman tidak ditemukan', body: html`<p class="lead">Alamat ini tidak dikenal.</p><div class="actions"><md-filled-button href="#/">Ke halaman awal</md-filled-button></div>` };
  }
  function paint() {
    const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean), key = parts.join('/');
    const moved = key !== ui.key;
    if (moved) {
      if (ui.key !== null) kept.set(ui.key, { query: ui.query, all: ui.all, open: ui.open, scroll: window.scrollY });
      if (!(parts[0] === 'siswa' && parts.length === 2)) ui.done = null; // pesan selesai hanya untuk beranda siswa
      Object.assign(ui, { key, query: '', all: false, open: new Set(), practice: null, focus: null }, kept.get(key));
      announce('');
    }
    const v = view(parts);
    const failed = [...cache.values()].filter((e) => e.error && e.data !== undefined); // data lama tampil, yang baru gagal dimuat
    const reload = () => { failed.forEach((e) => { e.error = null; e.stale = true; }); draw(); };
    const tab = (href, label) => html`<a href="#/${href}" aria-current=${v.tab === href ? 'page' : nothing}>${label}</a>`;
    render(html`<div class="shell">
      <a class="skip" href="#/${key}" @click=${(e) => { e.preventDefault(); document.querySelector('main').focus(); }}>Lewati ke isi</a>
      <header class="bar">
        <a class="brand" href="#/">neuroretain</a>
        ${v.role ? html`<span class="bar__role">${v.role === 'guru' ? 'Guru, kelas 7A' : 'Siswa'}</span><md-text-button class="bar__switch" href="#/">Ganti peran</md-text-button>` : nothing}
      </header>
      ${v.role === 'guru' ? html`<nav class="tabs" aria-label="Bagian guru">${tab('guru', 'Perlu diulang')}${tab('guru/siswa', 'Siswa')}</nav>` : nothing}
      <main tabindex="-1">
        <div class="head">${v.back ? html`<a class="back" href=${v.back[0]}>${icon('arrow_back')}${v.back[1]}</a>` : nothing}<h1 tabindex="-1" lang=${v.lang || nothing}>${v.title}</h1></div>
        ${failed.length ? problem({ title: 'Data terbaru gagal dimuat', detail: 'Yang tampil adalah data sebelumnya.' }, html`<md-filled-button @click=${reload}>Muat ulang</md-filled-button>`) : nothing}
        ${v.body}
      </main>
      <footer>Demo dengan data siswa rekaan. Perkiraan model bisa keliru. ${key === 'model' ? html`<a href="#/">Ke halaman awal</a>` : html`<a href="#/model">Tentang model</a>`}</footer>
    </div>`, document.getElementById('root'));
    document.title = v.title + ' | neuroretain';
    if (moved && ui.started) { // pindah halaman: fokus ke judul; gulungan kembali ke tempat terakhir di rute itu
      document.querySelector('h1').focus({ preventScroll: true });
      window.scrollTo(0, (kept.get(key) || {}).scroll || 0);
    }
    if (ui.focus) { // fokus yang diminta sebuah aksi, setelah sasarannya ada di halaman
      const target = document.querySelector(ui.focus);
      if (target) { target.focus(); ui.focus = null; }
    }
    ui.started = true;
  }
  window.addEventListener('hashchange', draw);
  draw();
})();
