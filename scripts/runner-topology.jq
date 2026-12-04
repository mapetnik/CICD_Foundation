def require($ok; $message): if $ok then . else error($message) end;
def subscription_id:
  type == "string" and test("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
  and (gsub("[0-]"; "") | length > 0);
def cost_tag: type == "string" and test("[^[:space:]]") and (contains("__") | not);
def resource_name: type == "string" and test("^[a-zA-Z0-9_.()-]+$");

def topology($runner):
. as $config |
if $runner.enabled != true then {enabled:false}
else
  require(.global.subscription_id | subscription_id; "Set the Platform Ops subscription ID") |
  require(.global.tags | all(.cost_center, .owner; cost_tag); "Set non-placeholder cost_center and owner tags") |
  require((if .platform_ops.subscription_budget != null then .platform_ops.subscription_budget.enabled else .global.platform_management.budgets.enabled end) == true and
    (.global.contacts.budget_alert_emails | type == "array" and length > 0 and
       all(.[]; type == "string" and test("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$")));
    "Enable the Platform Ops subscription_budget with valid alert mailboxes") |
  require($runner.monitoring.vm_sku_hourly_eur | type == "number" and . > 0; "Configure the positive VM SKU hourly EUR rate") |
  require($runner.network.private_dns_zone_ref | resource_name; "Select network.private_dns_zones by reference") |
  require($runner.network.storage_dns_zone_ids == null; "Use a DNS profile reference as the single source") |
  (if $runner.network.private_dns_zone_ref == "central" and .network.central_private_dns.enabled == true then
    {resource_group_name: .network.central_private_dns.resource_group_name, subscription_ref: (.network.central_private_dns.subscription_ref // "platform")}
  else .network.private_dns_zones[$runner.network.private_dns_zone_ref] end) as $dns |
  require($dns.resource_group_name | resource_name; "The selected DNS profile requires a resource group name") |
  require($dns.subscription_ref == "platform" or $dns.subscription_ref == "connectivity"; "DNS subscription_ref must be platform or connectivity") |
  {platform: .global.subscription_id, connectivity: .network.connectivity.subscription_id} as $subscriptions |
  require($subscriptions[$dns.subscription_ref] | subscription_id; "Set the referenced DNS subscription ID") |
  require(all($runner.network.runner_subnet_ref, $runner.network.functions_subnet_ref, $runner.network.private_endpoint_subnet_ref;
    (split(".")) as $p |
    (($config.network.spokes[$p[1]][$p[2]]) // {}) as $managed |
    (($config.network.external_runner_spokes[($p[:3] | join("."))]) // {}) as $external |
    ($p[0] == "spokes" and ($p | length) == 4) and
    (if $external == {} then $managed.enabled == true and ($managed.subnets | has($p[3]))
    else $managed.enabled != true
      and ($external.resource_group_name | resource_name) and ($external.name | resource_name)
      and ($external.subnets | type == "array" and index($p[3]) != null) end));
    "Runner subnet references must resolve to exactly one managed or external spoke") |
  (.image_definitions[$runner.image_key] // .compute_gallery.images[$runner.image_key]) as $definition |
  ($definition.definition_id // (if .image_definitions[$runner.image_key] != null then
      "/subscriptions/\($subscriptions.platform)/resourceGroups/\(.compute_gallery.resource_group)/providers/Microsoft.Compute/galleries/\(.compute_gallery.name)/images/\($runner.image_key)"
    else null end)) as $image |
  require($image | type == "string" and test("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft[.]Compute/galleries/[^/]+/images/[^/]+$"; "i");
    "Set the selected Compute Gallery definition ID") |
  ($image | split("/")[2]) as $gallery_subscription |
  require($gallery_subscription | subscription_id; "Set a valid Gallery subscription ID") |
  require(($gallery_subscription | ascii_downcase) == ($subscriptions.platform | ascii_downcase) or
    all(($definition.versions // {})[]; .enabled != true);
    "Publish cross-subscription runner image versions in the Gallery subscription before activation") |
  {
    enabled:true, platform_subscription: $subscriptions.platform,
    dns_subscription: $subscriptions[$dns.subscription_ref], gallery_subscription: $gallery_subscription,
    dns_group: $dns.resource_group_name, gallery_definition: $image,
    rbac_requirements: [
      (if ($subscriptions[$dns.subscription_ref] | ascii_downcase) != ($subscriptions.platform | ascii_downcase)
        then {resource:"DNS", target:($subscriptions[$dns.subscription_ref] + " / " + $dns.resource_group_name),
              role:"Private DNS Zone Contributor"} else empty end),
      (if ($gallery_subscription | ascii_downcase) != ($subscriptions.platform | ascii_downcase)
        then {resource:"Compute Gallery", target:$image, role:"Reader"} else empty end)
    ]
  }
end;
add | . as $config |
[(.platform_ops.github_vmss_runners // {} | to_entries[]) as $item |
  $config | topology($item.value) | . + {instance: $item.key}] |
{enabled: any(.[]; .enabled), pools: ., rbac_requirements: [.[].rbac_requirements[]?]}
