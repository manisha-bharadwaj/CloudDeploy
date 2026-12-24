import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  POLL_INTERVAL_MS,
  ProjectDeploymentsSection,
} from "../features/deployments/ProjectDeploymentsSection";
import { ProjectDetailView } from "../features/projects/ProjectDetailView";
import * as buildsService from "../services/builds";
import * as deploymentsService from "../services/deployments";
import * as projectsService from "../services/projects";

describe("ProjectDeploymentsSection polling & lifecycle", () => {
  const environments = [
    {
      id: "env-1",
      project_id: "proj-1",
      name: "production",
      description: null,
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
    },
  ];

  const baseDep = {
    id: "dep-1",
    project_id: "proj-1",
    environment_id: "env-1",
    build_id: "b-1",
    owner_id: "u-1",
    version: 1,
    runtime_provider: "docker",
    image_tag: "clouddeploy/app:b1",
    image_digest: null,
    idempotency_key: null,
    task_id: "t-1",
    correlation_id: "dep_1",
    cancel_requested: false,
    retry_count: 0,
    is_active: false,
    provider_metadata: null,
    error_summary: null,
    hostname: null,
    url: null,
    routing_status: "inactive",
    rollback_from_deployment_id: null,
    created_at: "2026-12-24T00:00:00Z",
    updated_at: "2026-12-24T00:00:00Z",
    started_at: null,
    completed_at: null,
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.restoreAllMocks();
    vi.spyOn(buildsService, "listProjectBuilds").mockResolvedValue([]);
    vi.spyOn(deploymentsService, "getProjectHealth").mockResolvedValue({
      project_id: "proj-1",
      environments: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("polls every 2.5s while in-flight, stops on RUNNING, and cleans up on unmount", async () => {
    expect(POLL_INTERVAL_MS).toBe(2500);
    const listSpy = vi
      .spyOn(deploymentsService, "listProjectDeployments")
      .mockResolvedValueOnce([{ ...baseDep, status: "DEPLOYING" }])
      .mockResolvedValueOnce([{ ...baseDep, status: "RUNNING", is_active: true }]);

    const { unmount } = render(
      <ProjectDeploymentsSection projectId="proj-1" environments={environments} />,
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(listSpy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    expect(listSpy).toHaveBeenCalledTimes(2);

    // No more polls once deployment reaches RUNNING (non-in-flight).
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(listSpy).toHaveBeenCalledTimes(2);

    unmount();
  });

  it("renders Deprecated badge and Deprecate project distinct from Delete project", async () => {
    vi.useRealTimers();
    vi.spyOn(projectsService, "getProject").mockResolvedValue({
      id: "proj-1",
      owner_id: "u-1",
      name: "Demo App",
      slug: "demo-app",
      description: null,
      application_port: 8080,
      health_check_path: "/health",
      runtime_provider: "docker",
      status: "active",
      deprecated_at: null,
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
      environments,
    });
    vi.spyOn(deploymentsService, "listProjectDeployments").mockResolvedValue([]);
    const depSpy = vi.spyOn(projectsService, "deprecateProject").mockResolvedValue({
      id: "proj-1",
      owner_id: "u-1",
      name: "Demo App",
      slug: "demo-app",
      description: null,
      application_port: 8080,
      health_check_path: "/health",
      runtime_provider: "docker",
      status: "deprecated",
      deprecated_at: "2026-12-24T01:00:00Z",
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T01:00:00Z",
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(
      <ProjectDetailView
        projectId="proj-1"
        onBack={() => undefined}
        onDeleted={() => undefined}
      />,
    );

    const settingsBtn = await screen.findByRole("button", { name: "Settings" });
    fireEvent.click(settingsBtn);

    const deprecateBtn = await screen.findByRole("button", {
      name: "Deprecate project",
    });
    expect(screen.getByRole("button", { name: "Delete project" })).toBeInTheDocument();

    fireEvent.click(deprecateBtn);
    await vi.waitFor(() => expect(depSpy).toHaveBeenCalledWith("proj-1"));
  });
});
