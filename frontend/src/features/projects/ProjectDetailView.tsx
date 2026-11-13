import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  createEnvironment,
  deleteEnvironment,
  deleteProject,
  ENVIRONMENT_NAMES,
  getProject,
  RUNTIME_PROVIDERS,
  updateEnvironment,
  updateProject,
  type Environment,
  type EnvironmentName,
  type ProjectDetail,
} from "../../services/projects";

type ProjectDetailViewProps = {
  projectId: string;
  onBack: () => void;
  onDeleted: () => void;
};

export function ProjectDetailView({
  projectId,
  onBack,
  onDeleted,
}: ProjectDetailViewProps) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [slug, setSlug] = useState("");
  const [applicationPort, setApplicationPort] = useState("8000");
  const [healthCheckPath, setHealthCheckPath] = useState("/health");
  const [runtimeProvider, setRuntimeProvider] = useState("docker");

  const [environmentName, setEnvironmentName] = useState<EnvironmentName>(
    "development",
  );
  const [environmentDescription, setEnvironmentDescription] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const detail = await getProject(projectId);
      setProject(detail);
      setEnvironments(detail.environments);
      setName(detail.name);
      setDescription(detail.description ?? "");
      setSlug(detail.slug);
      setApplicationPort(String(detail.application_port));
      setHealthCheckPath(detail.health_check_path);
      setRuntimeProvider(detail.runtime_provider);
    } catch (loadError) {
      setError(
        loadError instanceof Error ? loadError.message : "Could not load the project",
      );
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleDeleteProject() {
    if (!project) {
      return;
    }
    if (!window.confirm(`Delete project "${project.name}"? This cannot be undone.`)) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await deleteProject(projectId);
      onDeleted();
    } catch (deleteError) {
      setError(
        deleteError instanceof Error ? deleteError.message : "Could not delete project",
      );
    }
  }

  async function handleUpdate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await updateProject(projectId, {
        name,
        description: description.trim() ? description.trim() : null,
        slug: slug.trim() ? slug.trim() : null,
        application_port: Number(applicationPort),
        health_check_path: healthCheckPath.trim(),
        runtime_provider: runtimeProvider,
      });
      setNotice("Project updated.");
      await load();
    } catch (updateError) {
      setError(updateError instanceof Error ? updateError.message : "Could not update project");
    } finally {
      setSaving(false);
    }
  }

  async function handleCreateEnvironment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await createEnvironment(projectId, {
        name: environmentName,
        description: environmentDescription.trim() ? environmentDescription.trim() : null,
      });
      setEnvironmentDescription("");
      setNotice(`Environment "${environmentName}" created.`);
      await load();
    } catch (createError) {
      setError(
        createError instanceof Error ? createError.message : "Could not create environment",
      );
    }
  }

  async function handleRenameEnvironment(environment: Environment, nextName: EnvironmentName) {
    if (nextName === environment.name) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await updateEnvironment(environment.id, { name: nextName });
      setNotice(`Environment renamed to "${nextName}".`);
      await load();
    } catch (updateError) {
      setError(
        updateError instanceof Error ? updateError.message : "Could not rename environment",
      );
    }
  }

  async function handleDeleteEnvironment(environment: Environment) {
    if (!window.confirm(`Delete environment "${environment.name}"?`)) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await deleteEnvironment(environment.id);
      setNotice(`Environment "${environment.name}" deleted.`);
      await load();
    } catch (deleteError) {
      setError(
        deleteError instanceof Error ? deleteError.message : "Could not delete environment",
      );
    }
  }

  if (loading) {
    return <p className="text-sm text-slate-400">Loading project…</p>;
  }

  if (!project) {
    return (
      <div className="space-y-4">
        <p className="text-sm text-rose-200">{error ?? "Project not found."}</p>
        <button
          className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-200"
          type="button"
          onClick={onBack}
        >
          Back to projects
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <button
            className="text-xs font-medium text-sky-400 hover:text-sky-300"
            type="button"
            onClick={onBack}
          >
            ← Back to projects
          </button>
          <h2 className="mt-1 text-xl font-semibold">{project.name}</h2>
          <p className="text-xs text-slate-400">
            {project.slug} · created {new Date(project.created_at).toLocaleString()}
          </p>
        </div>
      </div>

      {error ? (
        <p className="rounded-lg bg-rose-400/10 px-3 py-2 text-sm text-rose-200" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="rounded-lg bg-emerald-400/10 px-3 py-2 text-sm text-emerald-200" role="status">
          {notice}
        </p>
      ) : null}

      <form
        className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/60 p-5"
        onSubmit={handleUpdate}
      >
        <h3 className="text-sm font-semibold text-slate-200">Project settings</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-name">
              Name
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-name"
              required
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-slug">
              Slug
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-slug"
              maxLength={63}
              value={slug}
              onChange={(event) => setSlug(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-port">
              Application port
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-port"
              type="number"
              min={1}
              max={65535}
              required
              value={applicationPort}
              onChange={(event) => setApplicationPort(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-health-path">
              Health check path
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-health-path"
              required
              value={healthCheckPath}
              onChange={(event) => setHealthCheckPath(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-runtime">
              Runtime
            </label>
            <select
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-runtime"
              value={runtimeProvider}
              onChange={(event) => setRuntimeProvider(event.target.value)}
            >
              {RUNTIME_PROVIDERS.map((provider) => (
                <option key={provider} value={provider}>
                  {provider}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="detail-description">
              Description
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="detail-description"
              maxLength={500}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </div>
        </div>
        <button
          className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
          type="submit"
          disabled={saving}
        >
          {saving ? "Saving…" : "Save changes"}
        </button>
        <button
          className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-semibold text-slate-300 transition hover:border-rose-400 hover:text-rose-300"
          type="button"
          onClick={() => void handleDeleteProject()}
        >
          Delete project
        </button>
      </form>

      <section className="rounded-xl border border-slate-800 bg-slate-950/60 p-5">
        <h3 className="text-sm font-semibold text-slate-200">Environments</h3>
        {environments.length === 0 ? (
          <p className="mt-3 text-sm text-slate-400">
            No environments yet. Create development, staging, or production.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {environments.map((environment) => (
              <li
                key={environment.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 px-3 py-2"
              >
                <div>
                  <p className="text-sm font-medium">{environment.name}</p>
                  {environment.description ? (
                    <p className="text-xs text-slate-400">{environment.description}</p>
                  ) : null}
                </div>
                <div className="flex items-center gap-2">
                  <select
                    aria-label={`Rename ${environment.name}`}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs outline-none focus:border-sky-400"
                    value={environment.name}
                    onChange={(event) =>
                      void handleRenameEnvironment(
                        environment,
                        event.target.value as EnvironmentName,
                      )
                    }
                  >
                    {ENVIRONMENT_NAMES.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                  </select>
                  <button
                    className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-300 transition hover:border-rose-400 hover:text-rose-300"
                    type="button"
                    onClick={() => void handleDeleteEnvironment(environment)}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={handleCreateEnvironment}>
          <div className="space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="environment-name">
              New environment
            </label>
            <select
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="environment-name"
              value={environmentName}
              onChange={(event) =>
                setEnvironmentName(event.target.value as EnvironmentName)
              }
            >
              {ENVIRONMENT_NAMES.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </div>
          <div className="min-w-48 flex-1 space-y-1">
            <label className="block text-sm text-slate-300" htmlFor="environment-description">
              Description (optional)
            </label>
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm outline-none focus:border-sky-400"
              id="environment-description"
              maxLength={500}
              value={environmentDescription}
              onChange={(event) => setEnvironmentDescription(event.target.value)}
            />
          </div>
          <button
            className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400"
            type="submit"
          >
            Add environment
          </button>
        </form>
      </section>
    </div>
  );
}
