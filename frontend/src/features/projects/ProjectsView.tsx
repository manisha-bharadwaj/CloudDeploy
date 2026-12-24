import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { listProjectBuilds } from "../../services/builds";
import {
  listProjectDeployments,
  type DeploymentSummary,
} from "../../services/deployments";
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

type ProjectStats = {
  activeDeployments: number;
  succeededBuilds: number;
  failedDeployments: number;
  latestByProject: Record<string, DeploymentSummary | null>;
};

const EMPTY_FORM = {
  name: "",
  description: "",
  slug: "",
  application_port: "8000",
  health_check_path: "/health",
  runtime_provider: "docker",
};

const EMPTY_STATS: ProjectStats = {
  activeDeployments: 0,
  succeededBuilds: 0,
  failedDeployments: 0,
  latestByProject: {},
};

const INPUT_CLASS =
  "w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#172033] placeholder:text-slate-400 outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15";

const DEPLOY_BADGE: Record<string, string> = {
  RUNNING: "border-emerald-200 bg-emerald-50 text-emerald-700",
  FAILED: "border-red-200 bg-red-50 text-red-700",
  QUEUED: "border-amber-200 bg-amber-50 text-amber-700",
  CANCEL_REQUESTED: "border-amber-200 bg-amber-50 text-amber-700",
  STOPPED: "border-slate-200 bg-slate-100 text-slate-600",
  CANCELLED: "border-slate-200 bg-slate-100 text-slate-600",
  DELETED: "border-slate-200 bg-slate-100 text-slate-500",
};

function deploymentBadgeClass(status: string): string {
  return DEPLOY_BADGE[status] ?? "border-blue-200 bg-blue-50 text-blue-700";
}

export function ProjectsView({ onOpenProject }: ProjectsViewProps) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [stats, setStats] = useState<ProjectStats>(EMPTY_STATS);
  const [statsLoading, setStatsLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const loadStats = useCallback(async (projectList: Project[]) => {
    const sample = projectList.slice(0, 20);
    if (sample.length === 0) {
      setStats(EMPTY_STATS);
      return;
    }
    setStatsLoading(true);
    try {
      const results = await Promise.allSettled(
        sample.map(async (project) => {
          const [deployments, builds] = await Promise.all([
            listProjectDeployments(project.id, 20),
            listProjectBuilds(project.id, 20),
          ]);
          return { projectId: project.id, deployments, builds };
        }),
      );

      let activeDeployments = 0;
      let succeededBuilds = 0;
      let failedDeployments = 0;
      const latestByProject: Record<string, DeploymentSummary | null> = {};

      for (const result of results) {
        if (result.status !== "fulfilled") {
          continue;
        }
        const { projectId, deployments, builds } = result.value;
        latestByProject[projectId] = deployments[0] ?? null;
        for (const dep of deployments) {
          if (dep.is_active && dep.status === "RUNNING") {
            activeDeployments += 1;
          }
          if (dep.status === "FAILED") {
            failedDeployments += 1;
          }
        }
        for (const build of builds) {
          if (build.status === "succeeded") {
            succeededBuilds += 1;
          }
        }
      }

      setStats({
        activeDeployments,
        succeededBuilds,
        failedDeployments,
        latestByProject,
      });
    } finally {
      setStatsLoading(false);
    }
  }, []);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await listProjects();
      setProjects(list);
      void loadStats(list);
    } catch (loadError) {
      setError(
        loadError instanceof Error ? loadError.message : "Could not load projects",
      );
    } finally {
      setLoading(false);
    }
  }, [loadStats]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const filteredProjects = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) {
      return projects;
    }
    return projects.filter(
      (project) =>
        project.name.toLowerCase().includes(query) ||
        project.slug.toLowerCase().includes(query) ||
        project.runtime_provider.toLowerCase().includes(query),
    );
  }, [projects, searchQuery]);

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
      setError(
        createError instanceof Error
          ? createError.message
          : "Could not create project",
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(project: Project) {
    if (
      !window.confirm(`Delete project "${project.name}"? This cannot be undone.`)
    ) {
      return;
    }
    setError(null);
    try {
      await deleteProject(project.id);
      await loadProjects();
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete project",
      );
    }
  }

  return (
    <div className="space-y-6">
      {/* Top header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#172033]">
            Projects
          </h1>
          <p className="mt-1 text-sm text-[#64748B]">
            Deploy and manage your containerized HTTP applications.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative min-w-52 flex-1 sm:flex-none">
            <svg
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#64748B]"
              viewBox="0 0 16 16"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M7.25 12.5a5.25 5.25 0 1 0 0-10.5 5.25 5.25 0 0 0 0 10.5Zm4.1-1.15L14 14"
                stroke="currentColor"
                strokeWidth="1.4"
                strokeLinecap="round"
              />
            </svg>
            <input
              type="search"
              aria-label="Search projects"
              placeholder="Search projects…"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              className="w-full rounded-lg border border-[#CBD5E1] bg-white py-2 pr-3 pl-9 text-sm text-[#172033] placeholder:text-slate-400 outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:w-60"
            />
          </div>

          <button
            className="rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/40"
            type="button"
            onClick={() => setShowForm((current) => !current)}
          >
            {showForm ? "Cancel" : "New project"}
          </button>
        </div>
      </div>

      {/* Overview metrics (computed strictly from real API responses) */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3.5">
          <p className="text-xs font-medium text-[#64748B]">Total projects</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-[#172033]">
            {loading ? "—" : projects.length}
          </p>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3.5">
          <p className="text-xs font-medium text-[#64748B]">Active deployments</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-emerald-700">
            {loading || statsLoading ? "—" : stats.activeDeployments}
          </p>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3.5">
          <p className="text-xs font-medium text-[#64748B]">Successful builds</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-[#172033]">
            {loading || statsLoading ? "—" : stats.succeededBuilds}
          </p>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3.5">
          <p className="text-xs font-medium text-[#64748B]">Failed deployments</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-red-700">
            {loading || statsLoading ? "—" : stats.failedDeployments}
          </p>
        </div>
      </div>

      {error ? (
        <p
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      ) : null}

      {/* Inline create project form */}
      {showForm ? (
        <form
          className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-xs"
          onSubmit={handleCreate}
        >
          <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
            <h2 className="text-sm font-semibold text-[#172033]">
              Create a new project
            </h2>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-name"
              >
                Name
              </label>
              <input
                className={INPUT_CLASS}
                id="project-name"
                required
                maxLength={100}
                placeholder="My HTTP App"
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-slug"
              >
                Slug (optional)
              </label>
              <input
                className={INPUT_CLASS}
                id="project-slug"
                placeholder="generated from the name"
                maxLength={63}
                value={form.slug}
                onChange={(event) => setForm({ ...form, slug: event.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-port"
              >
                Application port
              </label>
              <input
                className={INPUT_CLASS}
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
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-health-path"
              >
                Health check path
              </label>
              <input
                className={INPUT_CLASS}
                id="project-health-path"
                required
                value={form.health_check_path}
                onChange={(event) =>
                  setForm({ ...form, health_check_path: event.target.value })
                }
              />
            </div>
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-runtime"
              >
                Runtime
              </label>
              <select
                className={INPUT_CLASS}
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
            <div className="space-y-1.5">
              <label
                className="block text-xs font-medium text-[#172033]"
                htmlFor="project-description"
              >
                Description (optional)
              </label>
              <input
                className={INPUT_CLASS}
                id="project-description"
                maxLength={500}
                value={form.description}
                onChange={(event) =>
                  setForm({ ...form, description: event.target.value })
                }
              />
            </div>
          </div>

          <div className="flex items-center gap-2 pt-1">
            <button
              className="rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
              type="submit"
              disabled={saving}
            >
              {saving ? "Creating…" : "Create project"}
            </button>
            <button
              className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-2 text-sm font-medium text-[#64748B] transition hover:bg-[#F8FAFC] hover:text-[#172033]"
              type="button"
              onClick={() => setShowForm(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : null}

      {/* Projects table */}
      {loading ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-6 py-12 text-center text-sm text-[#64748B]">
          Loading projects…
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-lg border border-dashed border-[#CBD5E1] bg-white px-6 py-14 text-center">
          <h2 className="text-sm font-semibold text-[#172033]">No projects yet</h2>
          <p className="mt-1 text-sm text-[#64748B]">
            Create your first project to upload source code, build a Docker image,
            and deploy it locally.
          </p>
          <button
            type="button"
            onClick={() => setShowForm(true)}
            className="mt-4 rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF]"
          >
            New project
          </button>
        </div>
      ) : filteredProjects.length === 0 ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white px-6 py-12 text-center text-sm text-[#64748B]">
          No projects match &ldquo;{searchQuery.trim()}&rdquo;.
        </div>
      ) : (
        <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Project</th>
                  <th className="px-4 py-3">Latest deployment</th>
                  <th className="px-4 py-3">Port &amp; runtime</th>
                  <th className="px-4 py-3">Health path</th>
                  <th className="px-4 py-3">Updated</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {filteredProjects.map((project) => {
                  const latest = stats.latestByProject[project.id] ?? null;
                  return (
                    <tr
                      key={project.id}
                      className="transition hover:bg-[#F8FAFC]"
                    >
                      <td className="px-4 py-3.5">
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => onOpenProject(project.id)}
                            className="text-left font-medium text-[#172033] transition hover:text-[#2563EB]"
                          >
                            {project.name}
                          </button>
                          {project.status === "deprecated" ? (
                            <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700">
                              Deprecated
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-0.5 font-mono text-xs text-[#64748B]">
                          {project.slug}
                        </p>
                      </td>
                      <td className="px-4 py-3.5">
                        {latest ? (
                          <div className="space-y-1">
                            <div className="flex items-center gap-2">
                              <span
                                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${deploymentBadgeClass(latest.status)}`}
                              >
                                {latest.status}
                              </span>
                              <span className="text-xs text-[#64748B]">
                                v{latest.version}
                              </span>
                            </div>
                            {latest.url && latest.routing_status === "active" ? (
                              <a
                                href={latest.url}
                                target="_blank"
                                rel="noreferrer"
                                className="block max-w-56 truncate font-mono text-[11px] text-[#2563EB] hover:underline"
                              >
                                {latest.url}
                              </a>
                            ) : null}
                          </div>
                        ) : (
                          <span className="text-xs text-[#64748B]">
                            No deployments
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-xs text-[#64748B]">
                        <span className="font-mono text-[#172033]">
                          :{project.application_port}
                        </span>
                        <span className="mx-1.5 text-slate-300">·</span>
                        <span>{project.runtime_provider}</span>
                      </td>
                      <td className="px-4 py-3.5 font-mono text-xs text-[#64748B]">
                        {project.health_check_path}
                      </td>
                      <td className="px-4 py-3.5 text-xs text-[#64748B]">
                        {new Date(project.updated_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex items-center justify-end gap-2">
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#172033] transition hover:border-[#2563EB] hover:text-[#2563EB]"
                            type="button"
                            onClick={() => onOpenProject(project.id)}
                          >
                            Open
                          </button>
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#64748B] transition hover:border-red-200 hover:bg-red-50 hover:text-red-700"
                            type="button"
                            onClick={() => void handleDelete(project)}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
