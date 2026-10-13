"""tenant-access.sh grants, records and revokes the deployer rights the tenant and management-group
templates need, and picks or creates the management group.

"does not have authorization to perform action 'Microsoft.Resources/deployments/validate/action'"
is what a tenant-scope deploy says when the deployer holds no RBAC at "/": an Entra role never
grants it. The driver must grant exactly the roles named, never record what it did not create,
print (not run) a write it was not allowed to ask about, and undo newest first with elevation last.
Run against a stub Azure CLI (fixtures/stub-az-access)."""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
AZURE = HERE.parents[2] / "templates" / "azure"
SCRIPT = AZURE / "_modules" / "tenant-access.sh"
STUB = HERE / "fixtures" / "stub-az-access"


def _run(tmp_path, *args, script=SCRIPT, **extra):
    azlog = tmp_path / "az.log"
    if not azlog.exists():
        azlog.write_text("")
    env = {"PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE_DIR": str(tmp_path), "USER_OID": "u-1", **extra}
    r = subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=60)
    return r, r.stdout + r.stderr, azlog.read_text()


def _state(tmp_path, setup=None):
    f = tmp_path / (f".abstract-azure-access.{setup}.record" if setup else ".abstract-azure-access.record")
    return f.read_text().splitlines() if f.exists() else []


def test_grant_entra_gives_root_deploy_rights_and_the_directory_role(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test", "--yes")
    assert r.returncode == 0, out
    assert ("role assignment create --assignee-object-id u-1 --assignee-principal-type User "
            "--role Contributor --scope / ") in log, log
    assert "rest --method post --url https://graph.microsoft.com/v1.0/roleManagement/directory/roleAssignments" in log
    assert '"principalId":"u-1","roleDefinitionId":"def-1","directoryScopeId":"/"' in log
    assert _state(tmp_path) == ["rbac|ra-1|Contributor|/|ada@contoso.test",
                                "entra|era-1|Security Administrator|ada@contoso.test"]


def test_grant_entra_role_override_and_skip(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test",
                       "--role", "Owner", "--no-entra-role", "--yes")
    assert r.returncode == 0, out
    assert "--role Owner --scope /" in log
    assert "roleManagement" not in log


def test_a_role_already_held_is_neither_created_nor_recorded(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test",
                       "--no-entra-role", "--yes", HELD="Contributor")
    assert r.returncode == 0, out
    assert "role assignment create" not in log
    assert "already held" in out
    assert _state(tmp_path) == []


def test_grant_policy_roles_on_the_management_group(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "log-policy", "--assignee", "ada@contoso.test",
                       "-m", "mg-abstract", "--yes")
    assert r.returncode == 0, out
    scope = "--scope /providers/Microsoft.Management/managementGroups/mg-abstract"
    assert f"--role Resource Policy Contributor {scope}" in log
    assert f"--role Role Based Access Control Administrator {scope}" in log
    assert "--scope / " not in log


def test_policy_grant_needs_a_management_group(tmp_path):
    r, out, _ = _run(tmp_path, "-a", "Grant", "--for", "appreg-policy", "--assignee", "ada@contoso.test", "--yes")
    assert r.returncode != 0
    assert "-m <management-group-id> is required" in out


def test_without_a_terminal_or_yes_a_write_is_printed_not_run(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test", "--no-entra-role")
    assert r.returncode == 0, out
    assert "role assignment create" in out  # printed for someone who holds the right
    assert "role assignment create" not in log  # and not run
    assert "not run" in out
    assert _state(tmp_path) == []


def test_a_refusal_says_who_must_run_it_and_records_nothing(tmp_path):
    r, out, _ = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test",
                     "--no-entra-role", "--yes",
                     ROLE_ASSIGN_ERR="ERROR: (AuthorizationFailed) The client does not have authorization")
    assert "you do not hold the right" in out and "Elevate" in out, out
    assert _state(tmp_path) == []


def test_mgcreate_uses_an_existing_group_and_creates_nothing(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--yes", MG_EXISTS="1")
    assert r.returncode == 0, out
    assert "management-group create" not in log
    assert _state(tmp_path) == []


def test_mgcreate_creates_and_records(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--display-name", "Abstract",
                       "--parent", "mg-platform", "--yes")
    assert r.returncode == 0, out
    assert ("account management-group create --name mg-abstract --display-name Abstract "
            "--parent mg-platform") in log
    assert _state(tmp_path) == ["mg|mg-abstract"]
    assert "Owner" in out


def test_mgcreate_warns_when_the_tenant_protects_the_hierarchy(tmp_path):
    _, out, _ = _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--yes",
                     HIER_JSON='[{"requireAuthorizationForGroupCreation": true}]')
    assert "Management Group Contributor" in out


def test_an_invalid_management_group_id_is_refused(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgCreate", "-m", "bad id!", "--yes")
    assert r.returncode != 0 and "not a valid management group id" in out
    assert "management-group create" not in log


def test_mgdefault_updates_existing_settings_instead_of_replacing_them(tmp_path):
    hier = ('[{"requireAuthorizationForGroupCreation": true, '
            '"defaultManagementGroup": "/providers/Microsoft.Management/managementGroups/tenant-1"}]')
    r, out, log = _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes", HIER_JSON=hier)
    assert r.returncode == 0, out
    assert "hierarchy-settings update --name tenant-1" in log
    assert "hierarchy-settings create" not in log
    assert _state(tmp_path) == ["mgdefault|/providers/Microsoft.Management/managementGroups/tenant-1|update|/providers/Microsoft.Management/managementGroups/mg-abstract"]


def test_mgdefault_creates_settings_when_there_are_none(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes")
    assert r.returncode == 0, out
    assert ("hierarchy-settings create --name tenant-1 --default-management-group "
            "/providers/Microsoft.Management/managementGroups/mg-abstract") in log


def test_mgaddsub_records_where_the_subscription_was_and_revoke_moves_it_back(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgAddSub", "-m", "mg-abstract", "-s", "sub-1", "--yes",
                       SUB_PARENT="mg-old")
    assert r.returncode == 0, out
    assert "management-group subscription add --name mg-abstract --subscription sub-1" in log
    assert _state(tmp_path) == ["mgsub|mg-abstract|sub-1|mg-old"]
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes")
    assert r.returncode == 0, out
    assert "management-group subscription add --name mg-old --subscription sub-1" in log
    assert _state(tmp_path) == []


def test_revoke_undoes_newest_first_and_elevation_last(tmp_path):
    _run(tmp_path, "-a", "Elevate", "--yes")
    _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test", "--yes")
    _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--yes")
    assert _state(tmp_path)[0] == "elevated|me-1|"  # no id readable yet, so Revoke falls back to the role
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes")
    assert r.returncode == 0, out
    writes = [line for line in log.splitlines()
              if " delete" in line and ("role assignment" in line or "management-group" in line
                                        or "--method delete" in line)]
    assert writes[0].startswith("az account management-group delete --name mg-abstract"), writes
    assert "roleAssignments/era-1" in writes[1]
    assert writes[2].startswith("az role assignment delete --ids ra-1")
    assert writes[3] == "az role assignment delete --assignee me-1 --role User Access Administrator --scope / --output none"
    assert _state(tmp_path) == []


def test_revoke_keeps_a_group_that_is_not_empty(tmp_path):
    _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--yes")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes", CHILDREN="2")
    assert "management-group delete" not in log
    assert "not deleted" in out
    assert _state(tmp_path) == ["mg|mg-abstract"]


def test_elevate_when_already_elevated_records_nothing(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Elevate", "--yes", HELD="User Access Administrator")
    assert r.returncode == 0, out
    assert "elevateAccess" not in log
    assert _state(tmp_path) == []


def test_every_wrapper_passes_access_through(tmp_path):
    for folder in ("azure-source-entra-id-logs-tenant", "azure-source-all-logs-management-group-policy",
                   "azure-access-app-registration-management-group-policy"):
        log = tmp_path / "az.log"
        log.write_text("")
        r, out, azlog = _run(tmp_path, "access", "MgCreate", "-m", "mg-x", "--yes",
                             script=AZURE / folder / "deploy.sh")
        assert r.returncode == 0, f"{folder}: {out}"
        assert "account management-group create --name mg-x" in azlog, folder
        # each template keeps its own record, so one template's Revoke cannot touch another's grants
        assert _state(tmp_path) == [] and _state(tmp_path, folder) == ["mg|mg-x"], folder


def test_one_template_s_revoke_leaves_another_template_s_grants_alone(tmp_path):
    policy = AZURE / "azure-source-all-logs-management-group-policy" / "deploy.sh"
    entra = AZURE / "azure-source-entra-id-logs-tenant" / "deploy.sh"
    _run(tmp_path, "access", "Grant", "--for", "log-policy", "--assignee", "ada@contoso.test", "-m", "mg-abstract",
         "--yes", script=policy)
    _run(tmp_path, "access", "Grant", "--for", "entra", "--assignee", "ada@contoso.test", "--no-entra-role", "--yes",
         script=entra)
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "access", "Revoke", "--yes", script=entra)
    assert r.returncode == 0, out
    assert log.count("role assignment delete") == 1 and "--ids ra-3" in log, log
    assert _state(tmp_path, "azure-source-all-logs-management-group-policy") == [
        "rbac|ra-1|Resource Policy Contributor|/providers/Microsoft.Management/managementGroups/mg-abstract|ada@contoso.test",
        "rbac|ra-2|Role Based Access Control Administrator|/providers/Microsoft.Management/managementGroups/mg-abstract|ada@contoso.test"]
    assert _state(tmp_path, "azure-source-entra-id-logs-tenant") == []


def test_mgaddsub_refuses_a_move_whose_origin_azure_will_not_say(tmp_path):
    # A move with no known origin could never be undone, so it is not made.
    r, out, log = _run(tmp_path, "-a", "MgAddSub", "-m", "mg-abstract", "-s", "sub-1", "--yes")
    assert r.returncode != 0
    assert "--from" in out and "subscription add" not in log
    assert _state(tmp_path) == []


def test_mgaddsub_takes_the_origin_from_the_operator_or_resource_graph(tmp_path):
    r, out, log = _run(tmp_path, "-a", "MgAddSub", "-m", "mg-abstract", "-s", "sub-1", "--from", "mg-old", "--yes")
    assert r.returncode == 0, out
    assert _state(tmp_path) == ["mgsub|mg-abstract|sub-1|mg-old"]
    r, out, _ = _run(tmp_path, "-a", "MgAddSub", "-m", "mg-other", "-s", "sub-2", "--from", "mg-wrong", "--yes",
                     SUB_PARENT="mg-real")
    assert r.returncode != 0 and "not in --from mg-wrong" in out
    r, out, _ = _run(tmp_path, "-a", "MgAddSub", "-m", "mg-other", "-s", "sub-3", "--yes", SUB_PARENT_GRAPH="mg-graph")
    assert r.returncode == 0, out
    assert _state(tmp_path)[-1] == "mgsub|mg-other|sub-3|mg-graph"


def test_revoke_keeps_a_move_whose_record_names_no_origin(tmp_path):
    (tmp_path / ".abstract-azure-access.record").write_text("mgsub|mg-abstract|sub-1|\n")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes")
    assert r.returncode == 0, out
    assert "subscription add" not in log and "move it back by hand" in out
    assert _state(tmp_path) == ["mgsub|mg-abstract|sub-1|"]


def test_elevation_is_revoked_by_the_assignment_id_it_created(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Elevate", "--yes", ELEVATED_ID="uaa-42")
    assert r.returncode == 0, out
    assert _state(tmp_path) == ["elevated|me-1|uaa-42"]
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes", ELEVATED_ID="uaa-42")
    assert "role assignment delete --ids uaa-42" in log
    assert "--role User Access Administrator" not in log  # never by role, which could remove another grant
    assert _state(tmp_path) == []


def test_revoke_keep_groups_removes_access_and_leaves_the_group_setup(tmp_path):
    _run(tmp_path, "-a", "Elevate", "--yes")
    _run(tmp_path, "-a", "MgCreate", "-m", "mg-abstract", "--yes")
    _run(tmp_path, "-a", "MgAddSub", "-m", "mg-abstract", "-s", "sub-1", "--yes", SUB_PARENT="mg-old")
    _run(tmp_path, "-a", "Grant", "--for", "log-policy", "--assignee", "ada@contoso.test", "-m", "mg-abstract", "--yes")
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--keep-groups", "--yes")
    assert r.returncode == 0, out
    assert "role assignment delete --ids ra-2" in log and "role assignment delete --ids ra-1" in log
    assert "--role User Access Administrator --scope /" in log
    assert "management-group delete" not in log and "subscription add" not in log
    assert _state(tmp_path) == ["mg|mg-abstract", "mgsub|mg-abstract|sub-1|mg-old"]


def test_usage_prints_the_whole_header_and_nothing_after_it(tmp_path):
    r, out, _ = _run(tmp_path, "-h")
    assert "Abstract Security - Azure tenant access" in out
    assert "holds the right. Reads no secrets and writes none." in out
    assert "set -euo" not in out and "=====" not in out


def test_a_held_role_matches_whatever_casing_azure_returns_the_scope_in(tmp_path):
    ns = "/subscriptions/s/resourceGroups/rg/providers/Microsoft.EventHub/namespaces/ns"
    r, out, log = _run(tmp_path, "-a", "Grant", "--for", "log-policy", "--assignee", "ada@contoso.test",
                       "-m", "mg-abstract", "--namespace", ns, "--yes",
                       HELD="Role Based Access Control Administrator", HELD_SCOPE=ns.lower())
    assert r.returncode == 0, out
    creates = [line for line in log.splitlines() if line.startswith("az role assignment create")]
    assert not [line for line in creates if f"--scope {ns} " in line], creates
    assert len(creates) == 2  # the two management-group roles, which were not held
    assert "already held directly" in out


def test_an_assignment_azure_says_exists_is_present_and_not_recorded(tmp_path):
    r, out, _ = _run(tmp_path, "-a", "Grant", "--for", "entra", "--assignee", "ada@contoso.test",
                     "--no-entra-role", "--yes",
                     ROLE_ASSIGN_ERR="ERROR: (RoleAssignmentExists) The role assignment already exists.")
    assert "already present" in out and "FAILED" not in out, out
    assert _state(tmp_path) == []


def test_revoke_with_nothing_recorded_here_shows_what_is_still_granted(tmp_path):
    r, out, log = _run(tmp_path, "-a", "Revoke", "--assignee", "ada@contoso.test", "-m", "mg-abstract",
                       HELD="User Access Administrator")
    assert r.returncode == 0, out
    assert "on this machine" in out and "everything recorded is undone" not in out
    assert "you are still elevated" in out
    assert "role assignment list --assignee ada@contoso.test --scope /" in log
    assert "role assignment list --assignee ada@contoso.test --scope /providers/Microsoft.Management/managementGroups/mg-abstract" in log
    assert " delete" not in log


def test_mgdefault_undo_deletes_the_settings_object_this_setup_created(tmp_path):
    # With no hierarchy settings before, MgDefault creates the object; undo removes it rather than
    # leaving one behind that pins the default to the root group.
    _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes")
    assert _state(tmp_path) == ["mgdefault||create|/providers/Microsoft.Management/managementGroups/mg-abstract"]
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes")
    assert r.returncode == 0, out
    assert "hierarchy-settings delete --name tenant-1 --yes" in log
    assert "hierarchy-settings update" not in log
    hier = '[{"defaultManagementGroup": "/providers/Microsoft.Management/managementGroups/tenant-1"}]'
    _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes", HIER_JSON=hier)
    assert _state(tmp_path) == ["mgdefault|/providers/Microsoft.Management/managementGroups/tenant-1|update|/providers/Microsoft.Management/managementGroups/mg-abstract"]
    (tmp_path / "az.log").write_text("")
    _run(tmp_path, "-a", "Revoke", "--yes", HIER_JSON='[{"defaultManagementGroup": "/providers/Microsoft.Management/managementGroups/mg-abstract"}]')
    assert "hierarchy-settings update --name tenant-1 --default-management-group /providers/Microsoft.Management/managementGroups/tenant-1" in (tmp_path / "az.log").read_text()


def test_a_refused_mgdefault_names_the_root_group_role_not_elevation(tmp_path):
    # Measured live 2026-10-13: User Access Administrator at "/" is refused settings/write on the
    # root group, so telling the operator to elevate would send them in a circle.
    err = ("ERROR: (AuthorizationFailed) The client does not have authorization to perform action "
           "'Microsoft.Management/managementGroups/settings/write'")
    r, out, _ = _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes", HIER_WRITE_ERR=err)
    assert r.returncode == 0, out
    assert "Hierarchy Settings Administrator or Owner on the root management group tenant-1" in out
    assert "run -a Elevate first" not in out
    assert _state(tmp_path) == []


def test_revoke_leaves_a_default_another_setup_changed_since(tmp_path):
    # Hierarchy settings are one tenant-wide object. If the default no longer points at the group this
    # setup chose, someone else owns the current value and this record is not ours to undo.
    _run(tmp_path, "-a", "MgDefault", "-m", "mg-abstract", "--yes")
    (tmp_path / "az.log").write_text("")
    other = '[{"defaultManagementGroup": "/providers/Microsoft.Management/managementGroups/mg-other"}]'
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes", HIER_JSON=other)
    assert r.returncode == 0, out
    assert "hierarchy-settings delete" not in log and "hierarchy-settings update" not in log
    assert "someone changed it since" in out
    assert _state(tmp_path) == ["mgdefault||create|/providers/Microsoft.Management/managementGroups/mg-abstract"]
    # once the default is ours again (the other setup undid its change), the delete goes ahead
    ours = '[{"defaultManagementGroup": "/providers/Microsoft.Management/managementGroups/mg-abstract"}]'
    (tmp_path / "az.log").write_text("")
    r, out, log = _run(tmp_path, "-a", "Revoke", "--yes", HIER_JSON=ours)
    assert "hierarchy-settings delete --name tenant-1 --yes" in log
    assert _state(tmp_path) == []
