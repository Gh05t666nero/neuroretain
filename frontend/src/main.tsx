import '@fontsource-variable/mona-sans'
import './styles.css'

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'

import { Shell } from './components/Shell'
import { Skeleton } from './components/ui'
import { RouteError } from './pages/RouteError'

// Tiap halaman dimuat saat dibuka pertama kali, jadi beranda tidak menunggu kode layar lain.
const router = createBrowserRouter([
  {
    Component: Shell,
    // Kerangka sementara selama kode halaman pertama dimuat.
    HydrateFallback: () => (
      <div className="mx-auto grid max-w-[1440px] gap-3 p-8" role="status" aria-label="Memuat">
        <Skeleton className="h-16" />
        <Skeleton className="h-64" />
      </div>
    ),
    children: [
      {
        errorElement: <RouteError />,
        children: [
          { index: true, lazy: () => import('./pages/Home') },
          { path: 'guru', lazy: () => import('./pages/TeacherOverview') },
          { path: 'guru/siswa', lazy: () => import('./pages/Roster') },
          { path: 'guru/siswa/:studentId', lazy: () => import('./pages/StudentForTeacher') },
          { path: 'siswa', lazy: () => import('./pages/PickStudent') },
          { path: 'siswa/:studentId', lazy: () => import('./pages/StudentHome') },
          { path: 'siswa/:studentId/latihan/:skillId', lazy: () => import('./pages/Practice') },
          { path: 'model', lazy: () => import('./pages/Model') },
          { path: '*', Component: RouteError, loader: () => { throw new Response('', { status: 404 }) } },
        ],
      },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
