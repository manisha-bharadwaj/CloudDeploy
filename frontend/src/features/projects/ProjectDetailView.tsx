import { useCallback, useEffect, useState, type FormEvent } from "react";

import { ProjectBuildsSection } from "../builds/ProjectBuildsSection";
import { ProjectDeploymentsSection } from "../deployments/ProjectDeploymentsSection";
import { EnvironmentVariablesSection } from "../environments/EnvironmentVariablesSection";
import {
  createEnvironment,
  deleteEnvironment,
  deleteProject,
  deprecateProject,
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

type ProjectTab = "deployments" | "builds" | "environments" | "settings";

const TABS: { id: ProjectTab; label: string }[] = [
  { id: "deployments", label: "Deployments" },
  { id: "builds", label: "Builds" },
  { id: "environments", label: "Environments & Variables" },
  { id: "settings", label: "Settings" },
];

const INPUT_CLASS =
  "w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#172033] placeholder:text-slate-400 outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15";

export function ProjectDetailView({
  projectId,
  onBack,
  onDeleted,
}: ProjectDetailViewProps) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [activeTab, setActiveTab] = useState<ProjectTab>("deployments");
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

  const [environmentName, setEnvironmentName] =
    useState<EnvironmentName>("development");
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
        loadError instanceof Error
          ? loadError.message
          : "Could not load the project",
      );
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleDeprecateProject() {
    if (!project) {
      return;
    }
    if (
      !window.confirm(
        `Deprecate project "${project.name}"? Active deployments and routes will be stopped, while history is preserved.`,
      )
    ) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await deprecateProject(projectId);
      setNotice("Project deprecated. Active deployments and routes stopped.");
      await load();
    } catch (depError) {
      setError(
        depError instanceof Error
          ? depError.message
          : "Could not deprecate project",
      );
    }
  }

  async function handleDeleteProject() {
    if (!project) {
      return;
    }
    if (
      !window.confirm(`Delete project "${project.name}"? This cannot be undone.`)
    ) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await deleteProject(projectId);
      onDeleted();
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete project",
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
        ...(slug.trim() ? { slug: slug.trim() } : {}),
        application_port: Number(applicationPort),
        health_check_path: healthCheckPath.trim(),
        runtime_provider: runtimeProvider,
      });
      setNotice("Project updated.");
      await load();
    } catch (updateError) {
      setError(
        updateError instanceof Error
          ? updateError.message
          : "Could not update project",
      );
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
        description: environmentDescription.trim()
          ? environmentDescription.trim()
          : null,
      });
      setEnvironmentDescription("");
      setNotice(`Environment "${environmentName}" created.`);
      await load();
    } catch (createError) {
      setError(
        createError instanceof Error
          ? createError.message
          : "Could not create environment",
      );
    }
  }

  async function handleRenameEnvironment(
    environment: Environment,
    nextName: EnvironmentName,
  ) {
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
        updateError instanceof Error
          ? updateError.message
          : "Could not rename environment",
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
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete environment",
      );
    }
  }

  if (loading) {
    return (
      <div className="rounded-lg border border-[#E2E8F0] bg-white px-6 py-12 text-center text-sm text-[#64748B]">
        Loading project…
      </div>
    );
  }

  if (!project) {
    return (
      <div className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-6">
        <p className="text-sm text-red-700">{error ?? "Project not found."}</p>
        <button
          className="rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#172033] hover:bg-[#F8FAFC]"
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
      {/* Project header */}
      <div className="space-y-1">
        <button
          className="inline-flex items-center gap-1 text-xs font-medium text-[#64748B] transition hover:text-[#2563EB]"
          type="button"
          onClick={onBack}
        >
          &larr; Projects
        </button>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-[#172033]">
              {project.name}
            </h1>
            {project.status === "deprecated" ? (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700">
                Deprecated
              </span>
            ) : null}
          </div>
          <p className="font-mono text-xs text-[#64748B]">
            {project.slug} · :{project.application_port} ·{" "}
            {project.health_check_path} · {project.runtime_provider}
          </p>
        </div>
        {project.description ? (
          <p className="text-sm text-[#64748B]">{project.description}</p>
        ) : null}
      </div>

      {/* Horizontal tabs */}
      <div className="overflow-x-auto border-b border-[#E2E8F0]">
        <nav
          aria-label="Project sections"
          className="-mb-px flex min-w-max items-center gap-6"
        >
          {TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  setActiveTab(tab.id);
                  setError(null);
                  setNotice(null);
                }}
                className={`border-b-2 px-0.5 py-2.5 text-sm font-medium transition ${
                  active
                    ? "border-[#2563EB] text-[#2563EB]"
                    : "border-transparent text-[#64748B] hover:border-slate-300 hover:text-[#172033]"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>
      </div>

      {error ? (
        <p
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      ) : null}
      {notice ? (
        <p
          className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-700"
          role="status"
        >
          {notice}
        </p>
      ) : null}

      {/* Tab content */}
      {activeTab === "deployments" ? (
        <ProjectDeploymentsSection
          projectId={projectId}
          environments={environments}
        />
      ) : null}

      {activeTab === "builds" ? (
        <ProjectBuildsSection projectId={projectId} />
      ) : null}

      {activeTab === "environments" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <section className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
            <div>
              <h2 className="text-sm font-semibold text-[#172033]">
                Environments
              </h2>
              <p className="mt-0.5 text-xs text-[#64748B]">
                Separate configuration and routes for development, staging, and
                production.
              </p>
            </div>

            {environments.length === 0 ? (
              <p className="rounded-lg border border-dashed border-[#CBD5E1] px-3 py-6 text-center text-xs text-[#64748B]">
                No environments yet. Create one below.
              </p>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] rounded-lg border border-[#E2E8F0]">
                {environments.map((environment) => (
                  <li
                    key={environment.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-[#172033]">
                        {environment.name}
                      </p>
                      {environment.description ? (
                        <p className="truncate text-xs text-[#64748B]">
                          {environment.description}
                        </p>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        aria-label={`Rename ${environment.name}`}
                        className="rounded-md border border-[#CBD5E1] bg-white px-2 py-1 text-xs text-[#172033] outline-none focus:border-[#2563EB]"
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
                        className="rounded-md border border-[#E2E8F0] px-2.5 py-1 text-xs font-medium text-[#64748B] transition hover:border-red-200 hover:bg-red-50 hover:text-red-700"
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

            <form
              className="space-y-3 border-t border-[#E2E8F0] pt-4"
              onSubmit={handleCreateEnvironment}
            >
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="environment-name"
                >
                  New environment
                </label>
                <select
                  className={INPUT_CLASS}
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
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="environment-description"
                >
                  Description (optional)
                </label>
                <input
                  className={INPUT_CLASS}
                  id="environment-description"
                  maxLength={500}
                  value={environmentDescription}
                  onChange={(event) =>
                    setEnvironmentDescription(event.target.value)
                  }
                />
              </div>
              <button
                className="w-full rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF]"
                type="submit"
              >
                Add environment
              </button>
            </form>
          </section>

          <div className="lg:col-span-7">
            <EnvironmentVariablesSection environments={environments} />
          </div>
        </div>
      ) : null}

      {activeTab === "settings" ? (
        <div className="max-w-3xl space-y-6">
          <form
            className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-5"
            onSubmit={handleUpdate}
          >
            <h2 className="text-sm font-semibold text-[#172033]">
              Project settings
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-name"
                >
                  Name
                </label>
                <input
                  className={INPUT_CLASS}
                  id="detail-name"
                  required
                  maxLength={100}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-slug"
                >
                  Slug
                </label>
                <input
                  className={INPUT_CLASS}
                  id="detail-slug"
                  maxLength={63}
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-port"
                >
                  Application port
                </label>
                <input
                  className={INPUT_CLASS}
                  id="detail-port"
                  type="number"
                  min={1}
                  max={65535}
                  required
                  value={applicationPort}
                  onChange={(event) => setApplicationPort(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-health-path"
                >
                  Health check path
                </label>
                <input
                  className={INPUT_CLASS}
                  id="detail-health-path"
                  required
                  value={healthCheckPath}
                  onChange={(event) => setHealthCheckPath(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-runtime"
                >
                  Runtime
                </label>
                <select
                  className={INPUT_CLASS}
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
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="detail-description"
                >
                  Description
                </label>
                <input
                  className={INPUT_CLASS}
                  id="detail-description"
                  maxLength={500}
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                />
              </div>
            </div>
            <div className="pt-1">
              <button
                className="rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
                type="submit"
                disabled={saving}
              >
                {saving ? "Saving…" : "Save changes"}
              </button>
            </div>
          </form>

          {project.status !== "deprecated" ? (
            <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-amber-200 bg-white p-5">
              <div>
                <h2 className="text-sm font-semibold text-amber-800">
                  Deprecate project
                </h2>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Stops running containers and removes routes while keeping all
                  build and deployment history read-only.
                </p>
              </div>
              <button
                className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-800 transition hover:bg-amber-100"
                type="button"
                onClick={() => void handleDeprecateProject()}
              >
                Deprecate project
              </button>
            </section>
          ) : null}

          <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-red-200 bg-white p-5">
            <div>
              <h2 className="text-sm font-semibold text-red-700">
                Delete project
              </h2>
              <p className="mt-0.5 text-xs text-[#64748B]">
                Permanently removes this project, its containers, routes, stored
                archives, and exclusive Docker images.
              </p>
            </div>
            <button
              className="rounded-lg border border-red-300 bg-red-50 px-4 py-2 text-sm font-medium text-red-700 transition hover:bg-red-100"
              type="button"
              onClick={() => void handleDeleteProject()}
            >
              Delete project
            </button>
          </section>
        </div>
      ) : null}
    </div>
  );
}
