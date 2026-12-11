import { ArrowRight01Icon } from '@hugeicons/core-free-icons'
import { Link } from 'react-router'

import { ErrorNotice, Icon, Loading, PageHeader } from '../components/ui'
import { useResource, type StudentSummary } from '../lib/api'

export function Component() {
  const roster = useResource<{ items: StudentSummary[] }>('/v1/students')
  return (
    <>
      <PageHeader title="Pilih namamu" />
      {!roster.data ? (
        roster.error ? <ErrorNotice error={roster.error} onRetry={roster.reload} /> : <Loading what="daftar nama" />
      ) : (
        // 30 nama habis dibagi 2, 3, dan 5 kolom: baris terakhir tidak bolong.
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          {roster.data.items.map((s) => (
            <li key={s.student_id}>
              <Link
                to={`/siswa/${s.student_id}`}
                className="flex h-14 items-center gap-3 rounded-inner bg-card px-4 transition-shadow hover:shadow-lift"
              >
                <span className="flex-1 font-medium">{s.display_name}</span>
                <Icon icon={ArrowRight01Icon} size={16} className="text-ink-muted" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
