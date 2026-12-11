import { Link, useRouteError } from 'react-router'

import { PageHeader } from '../components/ui'
import { buttonClass } from '../lib/style'

export function RouteError() {
  const error = useRouteError() as { status?: number } | undefined
  const missing = error?.status === 404
  return (
    <>
      <PageHeader
        title={missing ? 'Halaman tidak ditemukan' : 'Halaman ini gagal dimuat'}
        subtitle={missing ? 'Alamat ini tidak dikenal.' : 'Muat ulang halaman; bila masih gagal, jalankan ulang server.'}
      />
      <Link to="/" className={buttonClass('primary')}>
        Ke halaman awal
      </Link>
    </>
  )
}
