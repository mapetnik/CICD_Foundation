mock_provider "msgraph" {}

run "assign_groups" {
  command = apply
  variables {
    body = { displayName = "Test" }
    assignment_group_ids = [
      "11111111-1111-1111-1111-111111111111",
      "22222222-2222-2222-2222-222222222222",
    ]
    exclusion_group_ids = [
      "33333333-3333-3333-3333-333333333333",
    ]
  }
  assert {
    condition = (length(msgraph_resource_action.assign.body.assignments) == 3 &&
      msgraph_resource_action.assign.body.assignments[0].target.groupId == "11111111-1111-1111-1111-111111111111" &&
    msgraph_resource_action.assign.body.assignments[2].target["@odata.type"] == "microsoft.graph.exclusionGroupAssignmentTarget")
    error_message = "The action must submit configured inclusions and exclusions."
  }
}

run "clear_assignments" {
  command = plan
  variables {
    body                 = { displayName = "Test" }
    assignment_group_ids = []
  }
  assert {
    condition     = length(msgraph_resource_action.assign.body.assignments) == 0
    error_message = "Removing all group IDs must submit an empty assignment list."
  }
  assert {
    condition     = msgraph_resource_action.unassign_on_destroy.when == "destroy" && length(msgraph_resource_action.unassign_on_destroy.body.assignments) == 0
    error_message = "Destroy must clear all assignments on the policy first."
  }
}

run "reject_invalid_group" {
  command = plan
  variables {
    body                 = { displayName = "Test" }
    assignment_group_ids = ["not-a-uuid"]
  }
  expect_failures = [var.assignment_group_ids]
}
