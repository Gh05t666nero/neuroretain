import { Alert02Icon, Analytics01Icon } from '@hugeicons/core-free-icons'

import { Card, ErrorNotice, Loading, Meter, PageHeader } from '../components/ui'
import { useChartTable } from '../components/useChartTable'
import { useResource, type ModelCard } from '../lib/api'
import { longDay, metric, num, pct } from '../lib/format'

const SPLITS: [string, string][] = [
  ['test', 'Siswa baru, periode yang sama'],
  ['test_future', 'Siswa baru, periode berikutnya'],
]
const ROWS: [string, string, (v: number) => string][] = [
  ['auc', 'ROC AUC (0,5 = menebak; 1 = sempurna)', metric],
  ['accuracy', 'Akurasi', pct],
  ['majority_accuracy', 'Akurasi bila selalu menebak benar', pct],
  ['ece', 'Rata-rata selisih peluang dari kenyataan (ECE)', metric],
  ['n', 'Jumlah jawaban yang diuji', num],
]

export function Component() {
  const card = useResource<ModelCard>('/v1/model')
  const { table, toggle } = useChartTable()
  if (!card.data) {
    return (
      <>
        <PageHeader title="Tentang model" />
        {card.error ? <ErrorNotice error={card.error} onRetry={card.reload} /> : <Loading what="kartu model" />}
      </>
    )
  }
  const m = card.data
  const columns = SPLITS.filter(([key]) => m.metrics[key])
  return (
    <>
      <PageHeader
        title="Tentang model"
        subtitle={`Model menghitung peluang siswa menjawab benar pada percobaan pertama tanpa bantuan, untuk tiap materi. Dibuat ${longDay(m.created_at)}.`}
        stats={[
          { label: 'Materi', value: num(m.n_skills) },
          { label: 'Soal', value: num(m.n_items) },
        ]}
      />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          icon={Analytics01Icon}
          title="Kinerja pada data uji"
          subtitle="Diuji pada siswa yang tidak dipakai saat pelatihan"
          action={toggle('kinerja')}
        >
          {table ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[28rem] border-collapse text-left">
                <caption className="sr-only">Metrik model per bagian data uji</caption>
                <thead>
                  <tr className="text-[13px] text-ink-muted">
                    <th scope="col" className="py-2 pr-3 font-normal">Ukuran</th>
                    {columns.map(([key, label]) => (
                      <th key={key} scope="col" className="px-3 py-2 text-right font-normal">{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {ROWS.map(([key, label, format]) => (
                    <tr key={key} className="border-t border-line">
                      <th scope="row" className="py-3 pr-3 font-normal">{label}</th>
                      {columns.map(([split]) => (
                        <td key={split} className="tabular px-3 py-3 text-right">
                          {m.metrics[split][key] === undefined ? '' : format(m.metrics[split][key])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
              {columns.map(([split, label]) => {
                const values = m.metrics[split]
                return (
                  <div key={split} className="rounded-inner bg-raised p-4 shadow-lift">
                    <p className="text-[13px] text-ink-muted">{label}</p>
                    <p className="tabular mt-1 text-4xl tracking-[-0.04em]">{metric(values.auc)}</p>
                    <p className="text-[13px] text-ink-muted">ROC AUC, 0,5 = menebak dan 1 = sempurna</p>
                    <div className="mt-4 grid gap-3 text-[13px]">
                      {(['accuracy', 'majority_accuracy'] as const).map((key) =>
                        values[key] === undefined ? null : (
                          <div key={key}>
                            <div className="mb-1 flex justify-between">
                              <span>{key === 'accuracy' ? 'Akurasi model' : 'Pembanding: selalu menebak benar'}</span>
                              <span className="tabular">{pct(values[key])}</span>
                            </div>
                            <Meter value={values[key]} label={`${key === 'accuracy' ? 'Akurasi model' : 'Selalu menebak benar'} ${pct(values[key])}`} tone={key === 'accuracy' ? 'brand' : 'ink'} />
                          </div>
                        ),
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </Card>
        <Card icon={Alert02Icon} title="Keterbatasan" tone="tint">
          <ul className="grid grid-cols-1 gap-3 text-[13px]">
            {m.limitations.map((text) => (
              <li key={text} className="flex gap-2">
                <span aria-hidden="true" className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand" />
                <span>{text}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs break-all text-ink-muted">
            {m.name} · sha256 {m.sha256.slice(0, 16)}…
          </p>
        </Card>
      </div>
    </>
  )
}
