/** Announce a short status to screen readers (one shared polite live region). */
export function announce(text: string) {
  const region = document.getElementById('status')
  if (!region) return
  region.textContent = ''
  requestAnimationFrame(() => {
    region.textContent = text
  })
}
