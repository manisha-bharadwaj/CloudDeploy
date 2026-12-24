import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountSettingsView } from "../features/account/AccountSettingsView";
import { EnvironmentVariablesSection } from "../features/environments/EnvironmentVariablesSection";
import { ApiError } from "../services/auth";
import * as authService from "../services/auth";
import * as envVarsService from "../services/envVars";

describe("EnvironmentVariablesSection", () => {
  const environments = [
    {
      id: "env-1",
      project_id: "proj-1",
      name: "production" as const,
      description: null,
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
    },
  ];

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("masks secret values, clears input after creation, and never renders secret plaintext", async () => {
    vi.spyOn(envVarsService, "listEnvVars")
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        {
          id: "var-1",
          project_id: "proj-1",
          environment_id: "env-1",
          key: "APP_SECRET",
          is_secret: true,
          value: null,
          masked_value: "••••••••",
          created_at: "2026-12-24T00:00:00Z",
          updated_at: "2026-12-24T00:00:00Z",
        },
      ]);
    const createSpy = vi.spyOn(envVarsService, "createEnvVar").mockResolvedValue({
      id: "var-1",
      project_id: "proj-1",
      environment_id: "env-1",
      key: "APP_SECRET",
      is_secret: true,
      value: null,
      masked_value: "••••••••",
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
    });

    render(<EnvironmentVariablesSection environments={environments} />);

    await waitFor(() => {
      expect(
        screen.getByText("No environment variables configured for this environment."),
      ).toBeInTheDocument();
    });

    const keyInput = screen.getByLabelText("Variable key");
    const valueInput = screen.getByLabelText("Variable value") as HTMLInputElement;
    expect(valueInput.type).toBe("password");

    fireEvent.change(keyInput, { target: { value: "APP_SECRET" } });
    fireEvent.change(valueInput, { target: { value: "ultra-secret-value-123" } });
    fireEvent.click(screen.getByRole("button", { name: "Add variable" }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith("env-1", {
        key: "APP_SECRET",
        value: "ultra-secret-value-123",
        is_secret: true,
      });
    });

    expect(await screen.findByText("••••••••")).toBeInTheDocument();
    expect(valueInput.value).toBe("");
    expect(document.body.textContent).not.toContain("ultra-secret-value-123");
  });

  it("rejects invalid environment variable keys before calling the API", async () => {
    vi.spyOn(envVarsService, "listEnvVars").mockResolvedValue([]);
    const createSpy = vi.spyOn(envVarsService, "createEnvVar");

    render(<EnvironmentVariablesSection environments={environments} />);
    await waitFor(() => expect(envVarsService.listEnvVars).toHaveBeenCalled());

    fireEvent.change(screen.getByLabelText("Variable key"), {
      target: { value: "1INVALID-KEY" },
    });
    fireEvent.change(screen.getByLabelText("Variable value"), {
      target: { value: "val" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add variable" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Key must start");
    expect(createSpy).not.toHaveBeenCalled();
  });

  it("supports updating and deleting an existing variable", async () => {
    vi.spyOn(envVarsService, "listEnvVars").mockResolvedValue([
      {
        id: "var-1",
        project_id: "proj-1",
        environment_id: "env-1",
        key: "APP_GREETING",
        is_secret: false,
        value: "hello",
        masked_value: "hello",
        created_at: "2026-12-24T00:00:00Z",
        updated_at: "2026-12-24T00:00:00Z",
      },
    ]);
    const updateSpy = vi.spyOn(envVarsService, "updateEnvVar").mockResolvedValue({
      id: "var-1",
      project_id: "proj-1",
      environment_id: "env-1",
      key: "APP_GREETING",
      is_secret: false,
      value: "updated",
      masked_value: "updated",
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
    });
    const deleteSpy = vi.spyOn(envVarsService, "deleteEnvVar").mockResolvedValue();
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<EnvironmentVariablesSection environments={environments} />);
    await screen.findByText("APP_GREETING");

    fireEvent.click(screen.getByRole("button", { name: "Update" }));
    fireEvent.change(screen.getByLabelText("New value for APP_GREETING"), {
      target: { value: "updated" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save value" }));
    await waitFor(() =>
      expect(updateSpy).toHaveBeenCalledWith("var-1", { value: "updated" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith("var-1"));
  });
});

describe("AccountSettingsView & ApiError", () => {
  const user = {
    id: "user-1",
    email: "dev@example.com",
    is_active: true,
    created_at: "2026-12-24T00:00:00Z",
  };

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders audit logs and validates mismatched password confirmation", async () => {
    vi.spyOn(authService, "listAuditLogs").mockResolvedValue([
      {
        id: "aud-1",
        user_id: "user-1",
        action: "project.created",
        resource_type: "project",
        resource_id: "proj-12345678",
        ip_address: "127.0.0.1",
        detail: { slug: "demo" },
        created_at: "2026-12-24T00:00:00Z",
      },
    ]);
    const changeSpy = vi.spyOn(authService, "changePassword").mockResolvedValue();
    const onPasswordChanged = vi.fn();

    render(
      <AccountSettingsView user={user} onPasswordChanged={onPasswordChanged} />,
    );
    expect(await screen.findByText("project.created")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Current password"), {
      target: { value: "old-password-123" },
    });
    fireEvent.change(screen.getByLabelText("New password"), {
      target: { value: "new-password-456" },
    });
    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "different-password-789" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(changeSpy).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "new-password-456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));

    await waitFor(() =>
      expect(changeSpy).toHaveBeenCalledWith("old-password-123", "new-password-456"),
    );
    expect(onPasswordChanged).toHaveBeenCalledTimes(1);
  });

  it("constructs ApiError with HTTP status", () => {
    const err = new ApiError("Forbidden", 403);
    expect(err.name).toBe("ApiError");
    expect(err.status).toBe(403);
    expect(err.message).toBe("Forbidden");
  });
});
