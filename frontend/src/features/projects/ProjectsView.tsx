import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  createProject,
  deleteProject,
  listProjects,
  RUNTIME_PROVIDERS,
  type Project,
} from "../../services/projects";

type ProjectsViewProps = {
  onOpenProject: (projectId: string) => void;
};

const EMPTY_FORM = {
  name: "",
  description: "",
  slug: "",
  application_port: "8000",
  health_check_path: "/health",
  runtime_provider: "docker",
};

export function ProjectsView({ onOpenProject }: ProjectsViewProps) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [showForm, setShowForm] = useState(false);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProjects(await listProjects());
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Could not load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await createProject({
        name: form.name,
        description: form.description.trim() ? form.description.trim() : null,
        slug: form.slug.trim() ? form.slug.trim() : null,
        application_port: Number(form.application_port),
        health_check_path: form.health_check_path.trim(),
        runtime_provider: form.runtime_provider,
      });
      setForm(EMPTY_FORM);
      setShowForm(false);
      await loadProjects();
    } catch (createError) {
      setError(createError instanceof Error ? createError.message : "Could not create project");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(project: Project) {
    if (!window.confirm(`Delete project "${project.name}"? This cannot be undone.`)) {
      return;
    }
    setError(null);
    try {
      await deleteProject(project.id);
      await loadProjects();
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : "Could not delete project");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold">Projects</h2>
          <p className="text-sm text-slate-400">Applications you can build and deploy.</p>
        </div>
        <button
          className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400"
          type="button"
          onClick={() => setShowForm((current) => !current)}
        >
          {showForm ? "Cancel" : "New project"}
        </button>
      </div>

      {error ? (
        <p className="rounded-lg bg-rose-400/10 px-3 py-2 text-sm text-rose-200" role="alert">
          {error}
        </p>
      ) : null}

      {showForm ? (
        <form
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/60 p-5"
          onSubmit={handleCreate}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-name">
                Name
              </label>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-name"
                required
                maxLength={100}
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-slug">
                Slug (optional)
              </label>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-slug"
                placeholder="generated from the name"
                maxLength={63}
                value={form.slug}
                onChange={(event) => setForm({ ...form, slug: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-port">
                Application port
              </label>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-port"
                type="number"
                min={1}
                max={65535}
                required
                value={form.application_port}
                onChange={(event) =>
                  setForm({ ...form, application_port: event.target.value })
                }
              />
            </div>
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-health-path">
                Health check path
              </label>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-health-path"
                required
                value={form.health_check_path}
                onChange={(event) =>
                  setForm({ ...form, health_check_path: event.target.value })
                }
              />
            </div>
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-runtime">
                Runtime
              </label>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-runtime"
                value={form.runtime_provider}
                onChange={(event) =>
                  setForm({ ...form, runtime_provider: event.target.value })
                }
              >
                {RUNTIME_PROVIDERS.map((provider) => (
                  <option key={provider} value={provider}>
                    {provider}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="block text-sm text-slate-300" htmlFor="project-description">
                Description (optional)
              </label>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
                id="project-description"
                maxLength={500}
                value={form.description}
                onChange={(event) => setForm({ ...form, description: event.target.value })}
              />
            </div>
          </div>
          <button
            className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={saving}
          >
            {saving ? "Creating…" : "Create project"}
          </button>
        </form>
      ) : null}

      {loading ? (
        <p className="text-sm text-slate-400">Loading projects…</p>
      ) : projects.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-700 px-4 py-8 text-center text-sm text-slate-400">
          No projects yet. Create your first project to get started.
        </p>
      ) : (
        <ul className="space-y-3">
          {projects.map((project) => (
            <li
              key={project.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 px-4 py-3"
            >
              <div>
                <p className="font-medium">{project.name}</p>
                <p className="text-xs text-slate-400">
                  {project.slug} · port {project.application_port} · {project.health_check_path} ·{" "}
                  {project.runtime_provider}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400"
                  type="button"
                  onClick={() => onOpenProject(project.id)}
                >
                  Open
                </button>
                <button
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-300 transition hover:border-rose-400 hover:text-rose-300"
                  type="button"
                  onClick={() => void handleDelete(project)}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
