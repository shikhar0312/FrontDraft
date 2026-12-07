import { type ReactNode } from 'react'
import { names, type Link, type Section, type Theme } from './spec'

const layouts = {
  navbar: ['inline', 'centered'], hero: ['split', 'centered'],
  features: ['cards', 'list'], cta: ['centered', 'inline'], footer: ['inline', 'stacked'],
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>
}

function Text({ label, value, change, multiline = false }: {
  label: string; value: string; change: (value: string) => void; multiline?: boolean
}) {
  return <Field label={label}>{multiline
    ? <textarea rows={3} value={value} onChange={event => change(event.target.value)} />
    : <input value={value} onChange={event => change(event.target.value)} />}</Field>
}

function LinkFields({ link, onChange }: { link: Link; onChange: (value: Link) => void }) {
  return <>
    <Text label="Label" value={link.label} change={label => onChange({ ...link, label })} />
    <Text label="Link destination" value={link.href} change={href => onChange({ ...link, href })} />
  </>
}

export function SectionEditor({ section, change }: { section: Section; change: (section: Section) => void }) {
  return <>
    <h2>{names[section.type]}</h2>
    <Field label="Layout"><select value={section.variant} onChange={event => change({ ...section, variant: event.target.value } as Section)}>
      {layouts[section.type].map(layout => <option key={layout} value={layout}>{layout}</option>)}
    </select></Field>
    {'brand' in section && <Text label="Brand" value={section.brand} change={brand => change({ ...section, brand })} />}
    {'heading' in section && <Text label="Heading" value={section.heading} change={heading => change({ ...section, heading })} />}
    {'body' in section && <Text label="Body" value={section.body} change={body => change({ ...section, body })} multiline />}
    {section.type === 'hero' && <>
      <Text label="Eyebrow" value={section.eyebrow ?? ''} change={eyebrow => change({ ...section, eyebrow: eyebrow || null })} />
      <Text label="Image description" value={section.image_alt} change={image_alt => change({ ...section, image_alt })} />
      <Field label="Mobile order"><select value={section.mobile_order} onChange={event => change({ ...section, mobile_order: event.target.value === 'image-first' ? 'image-first' : 'content-first' })}>
        <option value="content-first">Text and button first</option><option value="image-first">Image first</option>
      </select></Field>
    </>}
    {section.type === 'footer' && <Text label="Note" value={section.note} change={note => change({ ...section, note })} multiline />}
    {'action' in section && <fieldset><legend>Button</legend>
      {section.action && <LinkFields link={section.action} onChange={action => change({ ...section, action })} />}
      {section.type !== 'cta' && (section.action
        ? <button type="button" onClick={() => change({ ...section, action: null })}>Remove button</button>
        : <button type="button" onClick={() => change({ ...section, action: { label: 'Learn more', href: '#top' } })}>Add button</button>)}
    </fieldset>}
    {'links' in section && <fieldset><legend>Navigation links</legend>
      {section.links.map((link, index) => <LinkFields key={index} link={link}
        onChange={value => change({ ...section, links: section.links.map((item, i) => i === index ? value : item) })} />)}
    </fieldset>}
    {section.type === 'features' && section.items.map((item, index) => {
      function update(value: typeof item) {
        if (section.type === 'features') change({ ...section, items: section.items.map((entry, i) => i === index ? value : entry) })
      }
      return <fieldset key={index}><legend>Feature {index + 1}</legend>
        <Text label="Title" value={item.title} change={title => update({ ...item, title })} />
        <Text label="Description" value={item.body} change={body => update({ ...item, body })} multiline />
      </fieldset>
    })}
  </>
}

const colors = { background: 'Background', foreground: 'Text', accent: 'Accent', accent_text: 'Button text', surface: 'Surface' } as const

export function ThemeEditor({ theme, change }: { theme: Theme; change: (theme: Theme) => void }) {
  return <fieldset><legend>Theme</legend>
    {Object.entries(colors).map(([name, label]) => {
      const key = name as keyof typeof colors
      return <label className="color-field" key={key}>{label}<input type="color" value={theme[key]}
        onChange={event => change({ ...theme, [key]: event.target.value })} /><code>{theme[key]}</code></label>
    })}
    <Field label="Section spacing"><select value={theme.spacing} onChange={event => change({ ...theme, spacing: event.target.value as Theme['spacing'] })}>
      <option value="compact">Compact</option><option value="comfortable">Comfortable</option><option value="spacious">Spacious</option>
    </select></Field>
  </fieldset>
}
