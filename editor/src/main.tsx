import { useEffect, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Field, SectionEditor, ThemeEditor } from './Inspector'
import { api, json, names, type PageSpec, type Project, type ProjectSummary } from './spec'
import './styles.css'

type Work = (path: string, options?: RequestInit) => Promise<void>

function App() {
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [project, setProject] = useState<Project | null>(null)
  const [draft, setDraft] = useState<PageSpec | null>(null)
  const [selected, setSelected] = useState('')
  const [width, setWidth] = useState<'desktop' | 'mobile'>('desktop')
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [draftPreview, setDraftPreview] = useState('')
  const [prompt, setPrompt] = useState('')
  const [figmaUrl, setFigmaUrl] = useState('')
  const [figmaOpen, setFigmaOpen] = useState(false)
  const section = draft?.sections.find(item => item.id === selected)
  const dirty = JSON.stringify(project?.spec) !== JSON.stringify(draft ?? undefined)

  function apply(result: Project) {
    setProject(result)
    setDraft(result.spec)
    setSelected(current => result.spec.sections.some(item => item.id === current)
      ? current : (result.spec.sections.find(item => item.type === 'hero') ?? result.spec.sections[0]).id)
    setProjects(current => current.some(item => item.id === result.id) ? current : [result, ...current])
    localStorage.setItem('frontdraft-project', result.id)
  }

  useEffect(() => {
    async function reopen() {
      try {
        const list = await api<ProjectSummary[]>('/projects')
        setProjects(list)
        const id = localStorage.getItem('frontdraft-project')
        if (id && list.some(item => item.id === id)) apply(await api<Project>('/projects/' + id))
      } catch (failure) {
        setError(String((failure as Error).message))
      } finally {
        setBusy(false)
      }
    }
    void reopen()
  }, [])

  const work: Work = async (path, options) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      apply(await api<Project>(path, options))
      setPrompt('')
      if (path === '/import/figma') { setFigmaOpen(false); setFigmaUrl('') }
      setNotice(path.endsWith('/undo') ? 'Edit undone' : 'Project saved')
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function switchProject(path: string, options?: RequestInit) {
    if (!dirty || window.confirm('Discard unsaved changes?')) void work(path, options)
  }

  const projectPath = project ? '/projects/' + project.id : ''
  useEffect(() => {
    if (!project || !draft || !dirty) {
      setDraftPreview('')
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const { html } = await api<{ html: string }>(projectPath + '/preview', {
          ...json('POST', { revision: project.revision, spec: draft }), signal: controller.signal,
        })
        if (!controller.signal.aborted) setDraftPreview(html)
      } catch {
        // Retain the last valid preview while fields are incomplete.
      }
    }, 250)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [project, projectPath, draft, dirty])

  const imageTypes = 'image/png,image/jpeg,image/webp'
  function upload(file: File | undefined, path: string, newProject = false) {
    if (!file) return
    if (!imageTypes.split(',').includes(file.type) || file.size > 8 * 1024 * 1024) {
      setError('Choose a PNG, JPEG, or WebP image up to 8 MB.')
      return
    }
    const options = { method: 'POST', headers: { 'Content-Type': file.type }, body: file }
    if (newProject) switchProject(path, options)
    else void work(path, options)
  }

  const action = (content: ReactNode) => <button className="primary" disabled={busy} onClick={() => switchProject('/projects/sample', { method: 'POST' })}>{content}</button>

  return <>
    <header className="topbar">
      <div className="wordmark"><span className="mark" aria-hidden="true">F</span>FrontDraft</div>
      <div className="top-actions">
        <label className="project-picker"><span className="visually-hidden">Open project</span>
          <select disabled={busy} value={project?.id ?? ''} onChange={event => switchProject('/projects/' + event.target.value)}>
            <option value="" disabled>Open project</option>
            {projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        {action('New sample')}
        <label className="upload-control">
          <span>Import screenshot</span>
          <input aria-label="Import screenshot" type="file" accept={imageTypes} disabled={busy} onChange={event => {
            upload(event.target.files?.[0], '/import/screenshot', true)
            event.target.value = ''
          }} />
        </label>
        <button aria-expanded={figmaOpen} aria-controls="figma-import" disabled={busy}
          onClick={() => setFigmaOpen(value => !value)}>Import Figma</button>
        {project && (dirty ? <button className="export" disabled title="Save edits before exporting">Export ZIP</button> : <a className="export" href={'/api' + projectPath + '/export'} download>Export ZIP <span aria-hidden="true">↗</span></a>)}
      </div>
    </header>
    {figmaOpen && <form className="figma-import" id="figma-import" onSubmit={event => {
      event.preventDefault()
      switchProject('/import/figma', json('POST', { url: figmaUrl }))
    }}>
      <Field label="Figma Design frame URL">
        <input type="url" value={figmaUrl} onChange={event => setFigmaUrl(event.target.value)} required
          maxLength={2048} placeholder="https://www.figma.com/design/…?node-id=1-2" disabled={busy} />
      </Field>
      <button className="primary" disabled={busy || !figmaUrl.trim()}>Import frame</button>
    </form>}
    <div className="feedback" aria-live="polite">
      {busy && <p>Working…</p>}{!busy && error && <p role="alert" className="error">{error}</p>}{!busy && !error && notice && <p>{notice}</p>}
    </div>
    {!project || !draft ? <main className="welcome">
      <div className="welcome-content">
        <span className="mark" aria-hidden="true">F</span>
        <h1>From reference to ready.</h1>
        <p>Open the sample landing page to edit its sections, preview them at different widths, and export a site.</p>
        {action('Open the sample →')}
      </div>
    </main> : <main className="workspace">
      <aside className="reference-pane" aria-label="Reference and sections">
        <h2>Reference</h2>
        {project.reference_url ? <a className="reference-image" href={project.reference_url} target="_blank" rel="noreferrer">
          <img src={project.reference_url} alt={`${project.name} design reference`} />
        </a> : <p>No design reference</p>}
        <h2 className="section-title">Sections</h2>
        <div className="section-list">{draft.sections.map(item => <button key={item.id} aria-pressed={selected === item.id} onClick={() => { setSelected(item.id); setPrompt('') }}>
          <span aria-hidden="true" className="section-icon">{{navbar: '☰', hero: '◧', features: '▦', cta: '↗', footer: '▬'}[item.type]}</span>
          {names[item.type]}<span className="section-arrow" aria-hidden="true">›</span>
        </button>)}</div>
      </aside>
      <section className="preview-pane" aria-label="Live preview">
        <div className="preview-toolbar">
          <div className="width-switch" aria-label="Preview width">
            <button aria-pressed={width === 'desktop'} onClick={() => setWidth('desktop')}>Desktop</button>
            <button aria-pressed={width === 'mobile'} onClick={() => setWidth('mobile')}>Mobile</button>
          </div>
          <small>Revision {project.revision}{dirty && ' · Unsaved edits'}</small>
        </div>
        <div className={'frame-area ' + width}>
          <iframe key={`${project.id}:${project.revision}`} title="Landing page preview" sandbox=""
            srcDoc={dirty && draftPreview ? draftPreview : undefined}
            src={'/api' + projectPath + '/preview?revision=' + project.revision} />
        </div>
      </section>
      <aside className="inspector" aria-label="Editor">
        {section && <SectionEditor section={section} change={replacement => setDraft({
          ...draft, sections: draft.sections.map(item => item.id === replacement.id ? replacement : item),
        })} />}
        {section?.type === 'hero' && <Field label="Upload hero image">
          <input type="file" accept={imageTypes} disabled={busy || dirty} onChange={event => {
            upload(event.target.files?.[0], `${projectPath}/sections/${section.id}/image?revision=${project.revision}`)
            event.target.value = ''
          }} />
        </Field>}
        {section && <form className="prompt-editor" onSubmit={event => {
          event.preventDefault()
          void work(`${projectPath}/sections/${section.id}/prompt`, json('POST', { revision: project.revision, prompt }))
        }}>
          <Field label="Edit this section with a prompt">
            <textarea value={prompt} maxLength={600} rows={3} disabled={busy || dirty}
              placeholder="Put the booking button above the photo on mobile"
              onChange={event => setPrompt(event.target.value)} />
          </Field>
          <button disabled={busy || dirty || !prompt.trim()}>Apply prompt</button>
          {dirty && <small>Save or discard your edits to use a prompt.</small>}
        </form>}
        <ThemeEditor theme={draft.theme} change={theme => setDraft({ ...draft, theme })} />
        <div className="inspector-actions">
          <button disabled={busy || !project.can_undo || dirty}
            onClick={() => void work(projectPath + '/undo', json('POST', { revision: project.revision }))}>Undo</button>
          {dirty && <button disabled={busy} onClick={() => setDraft(project.spec)}>Discard</button>}
          <button className="primary" disabled={busy || !dirty}
            onClick={() => void work(projectPath, json('PUT', { revision: project.revision, spec: draft }))}>Save edits</button>
        </div>
      </aside>
    </main>}
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
