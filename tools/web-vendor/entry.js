// Bagian Material Web (Material Design 3) yang dipakai demo, dibundel jadi satu berkas lokal.
// Daftar, opsi jawaban, dan navigasi memakai elemen HTML asli di app.js: Material Web sedang dalam
// mode pemeliharaan dan md-radio serta md-list-item bertautan punya celah aksesibilitas.
import '@material/web/button/filled-button.js';
import '@material/web/button/outlined-button.js';
import '@material/web/button/text-button.js';
import '@material/web/icon/icon.js';
import '@material/web/progress/linear-progress.js';
import {html, nothing, render} from 'lit';
import {unsafeHTML} from 'lit/directives/unsafe-html.js';
import {unsafeSVG} from 'lit/directives/unsafe-svg.js';

import arrow_back from '@material-symbols/svg-400/outlined/arrow_back.svg';
import cancel from '@material-symbols/svg-400/outlined/cancel.svg';
import check from '@material-symbols/svg-400/outlined/check.svg';
import check_circle from '@material-symbols/svg-400/outlined/check_circle.svg';
import chevron_right from '@material-symbols/svg-400/outlined/chevron_right.svg';
import error from '@material-symbols/svg-400/outlined/error.svg';
import groups from '@material-symbols/svg-400/outlined/groups.svg';
import hourglass_empty from '@material-symbols/svg-400/outlined/hourglass_empty.svg';
import replay from '@material-symbols/svg-400/outlined/replay.svg';
import school from '@material-symbols/svg-400/outlined/school.svg';
import search from '@material-symbols/svg-400/outlined/search.svg';

const icons = {arrow_back, cancel, check, check_circle, chevron_right, error, groups, hourglass_empty, replay, school, search};
window.M3 = {html, nothing, render, unsafeHTML, unsafeSVG, icons};
