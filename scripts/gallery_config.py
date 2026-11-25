"""Validate the managed Compute Gallery contract without Azure access."""

import re


ARM_IMAGE = re.compile(r"/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft\.Compute/images/[^/]+", re.I)
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def validate_managed_gallery(config):
    definitions = config.get("image_definitions")
    if definitions is None:
        return
    gallery = config["compute_gallery"]
    if (type(gallery.get("enabled")) is not bool or gallery.get("sharing") != "private"
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", gallery.get("name", ""))
            or not all(isinstance(gallery.get(key), str) and gallery[key].strip() and "__" not in gallery[key]
                       for key in ("resource_group", "location", "description"))):
        raise ValueError("Managed Compute Gallery requires a concrete container name, resource group and region with private sharing")
    if "images" in gallery:
        raise ValueError("Managed image definitions belong under image_definitions")
    for name, image in definitions.items():
        if type(image.get("enabled")) is not bool or "definition_id" in image:
            raise ValueError(f"Image {name} requires an enabled flag and a derived definition ID")
        if not gallery["enabled"] or not image["enabled"]:
            continue
        if (not SLUG.fullmatch(name) or not all(isinstance(image.get("identifier", {}).get(key), str)
                and SLUG.fullmatch(image["identifier"][key]) and "__" not in image["identifier"][key]
                for key in ("publisher", "offer", "sku"))
                or image.get("os_type") not in {"Windows", "Linux"}
                or image.get("os_state") not in {"Generalized", "Specialized"}
                or image.get("hyper_v_generation") != "V2"
                or image.get("security_type") not in {"TrustedLaunch", "Standard"}):
            raise ValueError(f"Image {name} requires a concrete publisher, offer and SKU and a valid image contract")
        for version, settings in image.get("versions", {}).items():
            if type(settings.get("enabled")) is not bool:
                raise ValueError(f"Image {name}/{version} requires an enabled flag")
            if settings["enabled"] and (
                not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
                or not ARM_IMAGE.fullmatch(settings.get("managed_image_id") or "")
                or not isinstance(settings.get("target_regions"), list) or not settings["target_regions"]
                or not all(isinstance(region, str) and re.fullmatch(r"[a-z0-9]+", region)
                           for region in settings["target_regions"])
            ):
                raise ValueError(f"Image {name}/{version} requires a managed_image_id ARM ID and target regions")
