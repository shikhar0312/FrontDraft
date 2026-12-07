export type Link = { label: string; href: string }
export type Theme = {
  background: string; foreground: string; accent: string; accent_text: string; surface: string
  spacing: 'compact' | 'comfortable' | 'spacious'
}

type Identity<Type, Variant> = { id: string; type: Type; variant: Variant }
export type Section =
  | (Identity<'navbar', 'inline' | 'centered'> & { brand: string; links: Link[]; action: Link | null })
  | (Identity<'hero', 'split' | 'centered'> & {
      eyebrow: string | null; heading: string; body: string; action: Link | null
      image: string | null; image_alt: string; mobile_order: 'content-first' | 'image-first'
    })
  | (Identity<'features', 'cards' | 'list'> & { heading: string; items: { title: string; body: string }[] })
  | (Identity<'cta', 'centered' | 'inline'> & { heading: string; body: string; action: Link })
  | (Identity<'footer', 'inline' | 'stacked'> & { brand: string; note: string; links: Link[] })

export type PageSpec = { version: 1; title: string; description: string; theme: Theme; sections: Section[] }
export type ProjectSummary = { id: string; name: string; source: string }
export type Project = ProjectSummary & { spec: PageSpec; revision: number; can_undo: boolean; reference_url: string | null }

export const names = { navbar: 'Navigation', hero: 'Hero', features: 'Feature grid', cta: 'Call to action', footer: 'Footer' }

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, options)
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail = error?.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map(item => `${item.loc.slice(1).join(' / ')} · ${item.msg}`).join('\n')
      : `Request failed (${response.status})`)
  }
  return response.json()
}

export function json(method: string, data: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}
