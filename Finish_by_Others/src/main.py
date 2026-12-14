import os
import json
import shutil
import sys
import re
from typing import List

def clean_sheet_name(raw: str) -> str:
    """Universal CAD sheet cleaner: strips parentheses/brackets, modifiers (SIM, TYP, OPP, REF), and trailing descriptions."""
    if not raw:
        return ""
    # 1. Remove anything inside parentheses (...), brackets [...], or braces {...}
    cleaned = re.sub(r"[\(\[\{].*?[\)\]\}]", "", raw)
    # 2. Strip common standalone CAD modifier keywords and anything following them
    cleaned = re.sub(r"\b(SIM|SIMILAR|TYP|TYPICAL|OPP|OPPOSITE|HAND|REF|REFERENCE|REV|REVISED|NTS|SEE\s+NOTE)\.?\b.*$", "", cleaned, flags=re.IGNORECASE)
    # 3. Strip trailing descriptions separated by a spaced hyphen or slash (e.g., "AE582 - FLOOR PLAN" -> "AE582")
    cleaned = re.sub(r"\s+[\-\/]\s+.*$", "", cleaned)
    # 4. Clean up any remaining trailing whitespace, hyphens, slashes, or punctuation
    return re.sub(r"[\s\-\/,]+$", "", cleaned).strip()

# Ensure the project root is in sys.path so 'from src...' imports work regardless of how it is executed
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.models.data_models import RuleDefinition, SubmittalMetadataItem, SubmittalValidation
from src.pipeline.stage2_arch_preprocessing import convert_schedule_excel_to_json, extract_visible_tags
from src.pipeline.stage3_rule_engine import execute_arch_rule
from src.pipeline.stage4_markup import apply_markup
from src.pipeline.stage5_output_handler import save_result
import copy

def load_json(filepath: str):
    with open(filepath, 'r') as f:
        return json.load(f)

def resolve_active_rule(base_rule: RuleDefinition, schedule_item: dict, match_field: str) -> RuleDefinition:
    """Flattens a generic rule by substituting the active code tag and description."""
    rule = copy.deepcopy(base_rule)
    
    item_lower = {k.lower(): v for k, v in schedule_item.items()}
    tag = item_lower.get("tag") or item_lower.get("code / tag")
    desc = item_lower.get("description", "")
    
    rule.active_code_tag = str(tag).strip() if tag else ""
    rule.active_description = str(desc).strip()
    
    has_note_template = getattr(rule, "note_template", None) is not None
    if has_note_template and rule.note_template.get("expected_notes_pattern"):
        patterns = rule.note_template["expected_notes_pattern"]
        resolved_notes = []
        import re
        tag_parts = [t.strip().upper() for t in re.split(r'[,/]', rule.active_code_tag) if t.strip()] if rule.active_code_tag else []
        
        for pattern in patterns:
            note_with_desc = pattern
            if rule.active_description:
                note_with_desc = note_with_desc.replace("{DESCRIPTION}", rule.active_description.upper())
                
            if "{TAG}" in note_with_desc and tag_parts:
                for t in tag_parts:
                    resolved_notes.append(note_with_desc.replace("{TAG}", t))
            else:
                resolved_notes.append(note_with_desc)
                
        resolved_notes = list(set(resolved_notes))
                
        if not rule.submittal_validation:
            rule.submittal_validation = SubmittalValidation(validation_type="note_presence", match_type="semantic", expected_notes=[])
            
        if not rule.submittal_validation.expected_notes:
            rule.submittal_validation.expected_notes = []
            
        rule.submittal_validation.expected_notes.extend(resolved_notes)
        
    views_override = item_lower.get("views_to_check")
    
    # If it's a string, convert it to a list
    if isinstance(views_override, str):
        views_override = [v.strip() for v in views_override.split(",") if v.strip()]
        
    if views_override and isinstance(views_override, list) and len(views_override) > 0:
        if hasattr(rule.view_applicability, "allowed_view_types"):
            rule.view_applicability.allowed_view_types = views_override
        else:
            rule.view_applicability["allowed_view_types"] = views_override
    else:
        print(f"WARNING: No valid 'views_to_check' found in schedule for tag '{rule.active_code_tag}'. Views for this item will remain empty and may be skipped.")
        
    return rule

def resolve_arch_paths(project_root: str, arch_ref: str) -> tuple[str, str]:
    """Resolve (arch_crop_image, arch_tags_json) from arch_ref across imported and legacy folders."""
    if not arch_ref or arch_ref == "NA":
        return "", ""

    imported_arch = os.path.join(project_root, "crop", "arch_crop")
    legacy_arch = os.path.join(project_root, "arch_crop")

    search_roots = []
    if os.path.isdir(imported_arch):
        for pdf_folder in sorted(os.listdir(imported_arch)):
            candidate_root = os.path.join(imported_arch, pdf_folder)
            if os.path.isdir(candidate_root):
                search_roots.append(candidate_root)
    search_roots.append(legacy_arch)

    if "/" in arch_ref:
        drawing_num_raw, sheet_name_raw = arch_ref.split("/", 1)
        drawing_num = drawing_num_raw.strip()
        sheet_name = clean_sheet_name(sheet_name_raw)
        stripped_num = drawing_num.lstrip("0") or "0"
        padded_num = drawing_num.zfill(2)
        num_variants = list(dict.fromkeys([drawing_num, stripped_num, padded_num]))

        for base in search_roots:
            for num in num_variants:
                img_path = os.path.join(base, sheet_name, f"{sheet_name}_{num}.pdf")
                if os.path.exists(img_path):
                    tags_path = os.path.join(base, sheet_name, f"{sheet_name}_{num}_tags.json")
                    return img_path, tags_path

        default_base = search_roots[0]
        return (
            os.path.join(default_base, sheet_name, f"{sheet_name}_{drawing_num}.pdf"),
            os.path.join(default_base, sheet_name, f"{sheet_name}_{drawing_num}_tags.json"),
        )

    sheet_name = clean_sheet_name(arch_ref)
    for base in search_roots:
        img_path = os.path.join(base, sheet_name, f"{sheet_name}.pdf")
        if os.path.exists(img_path):
            tags_path = os.path.join(base, sheet_name, f"{sheet_name}_tags.json")
            return img_path, tags_path

    # A sheet-only reference is safe only if it identifies exactly one view crop.
    sheet_candidates = []
    for base in search_roots:
        folder = os.path.join(base, sheet_name)
        if os.path.isdir(folder):
            sheet_candidates.extend(os.path.join(folder, n) for n in os.listdir(folder)
                                    if n.lower().endswith(".pdf"))
    if len(sheet_candidates) == 1:
        found = sheet_candidates[0]
        return found, os.path.splitext(found)[0] + "_tags.json"
    default_base = search_roots[0]
    return (
        os.path.join(default_base, sheet_name, f"{sheet_name}.pdf"),
        os.path.join(default_base, sheet_name, f"{sheet_name}_tags.json"),
    )


def resolve_selected_project_dir(project_root: str, selected_project: str | None) -> str:
    """Resolve the selected project directory, defaulting to project_root."""
    if not selected_project:
        return project_root
    if os.path.isabs(selected_project):
        return selected_project
    direct = os.path.join(project_root, selected_project)
    if os.path.isdir(direct):
        return direct
    nested = os.path.join(project_root, "projects", selected_project)
    if os.path.isdir(nested):
        return nested
    return direct


def resolve_schedule_paths(
    project_root: str,
    selected_project: str | None = None,
    custom_excel: str | None = None,
) -> tuple[str, str]:
    """Return (schedule_excel_path, schedule_json_path).

    When selected_project is omitted, keeps the root-folder behavior (schedule.xlsx / schedule.json).
    When selected_project is provided, uses <project-folder>/schedule/.
    """
    if not selected_project:
        schedule_json_path = os.path.join(project_root, "schedule.json")
        if custom_excel:
            schedule_excel_path = custom_excel if os.path.isabs(custom_excel) else os.path.join(project_root, custom_excel)
        else:
            schedule_excel_path = os.path.join(project_root, "schedule.xlsx")
        return schedule_excel_path, schedule_json_path

    selected_project_dir = resolve_selected_project_dir(project_root, selected_project)
    schedule_dir = os.path.join(selected_project_dir, "schedule")
    schedule_json_path = os.path.join(schedule_dir, "schedule.json")

    if custom_excel:
        src_excel = custom_excel
        if not os.path.isabs(custom_excel):
            for base in (schedule_dir, selected_project_dir, project_root):
                candidate = os.path.join(base, custom_excel)
                if os.path.exists(candidate):
                    src_excel = candidate
                    break
            else:
                src_excel = os.path.join(project_root, custom_excel)

        dest_excel = os.path.join(schedule_dir, os.path.basename(src_excel))
        if os.path.exists(src_excel) and os.path.abspath(src_excel) != os.path.abspath(dest_excel):
            os.makedirs(schedule_dir, exist_ok=True)
            shutil.copy2(src_excel, dest_excel)
            return dest_excel, schedule_json_path
        return (dest_excel if os.path.exists(dest_excel) else src_excel), schedule_json_path

    default_excel = os.path.join(schedule_dir, "schedule.xlsx")
    if os.path.exists(default_excel):
        return default_excel, schedule_json_path

    if os.path.isdir(schedule_dir):
        uploaded_excels = [
            os.path.join(schedule_dir, name)
            for name in os.listdir(schedule_dir)
            if name.lower().endswith(".xlsx") and not name.startswith("~$")
        ]
        if uploaded_excels:
            latest_excel = max(uploaded_excels, key=os.path.getmtime)
            return latest_excel, schedule_json_path

    return default_excel, schedule_json_path


def run_pipeline():
    print("Starting v1 PDF CAD QC Pipeline...")
    
    # Define Paths
    base_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(base_dir)
    
    rules_dir = os.path.join(project_root, "rules")
    output_dir = os.path.join(project_root, "Output")
    
    # ---------------------------------------------------------
    # Initial Loading & Argument Parsing
    # ---------------------------------------------------------
    target_file = None
    target_rule = None
    custom_excel = None
    selected_project = None
    target_tag = None
    target_desc = None
    
    # Parse CLI arguments in any order (optional --project, metadata JSON, rule JSON, schedule .xlsx, --target-tag, --target-desc)
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--project" and i + 1 < len(args):
            selected_project = args[i+1]
            i += 2
        elif arg == "--target-tag" and i + 1 < len(args):
            target_tag = args[i+1]
            i += 2
        elif arg == "--target-desc" and i + 1 < len(args):
            target_desc = args[i+1]
            i += 2
        elif arg.lower().endswith(".xlsx"):
            custom_excel = arg
            i += 1
        elif arg.lower().endswith(".json"):
            candidate = arg if os.path.isabs(arg) else os.path.join(project_root, arg)
            if target_file is None and os.path.exists(candidate) and os.path.dirname(arg):
                target_file = arg
            elif target_file is None and os.path.exists(candidate) and not os.path.exists(os.path.join(rules_dir, os.path.basename(arg))):
                target_file = arg
            else:
                target_rule = os.path.basename(arg)
            i += 1
        else:
            i += 1
            
    schedule_excel_path, schedule_json_path = resolve_schedule_paths(
        project_root, selected_project, custom_excel
    )

    # Load Rules
    rules: List[RuleDefinition] = []
    for rule_file in os.listdir(rules_dir):
        if rule_file.endswith(".json"):
            if target_rule and rule_file.lower() != target_rule.lower():
                continue
            rule_data = load_json(os.path.join(rules_dir, rule_file))
            if rule_data.get("validation_flow") == "arch_vs_submittal_v1":
                rules.append(RuleDefinition(**rule_data))
            
    if target_rule:
        print(f"Loaded {len(rules)} specific rule(s) matching: {target_rule}")
    else:
        print(f"Loaded {len(rules)} rules.")
    
    # Load Submittal Views Metadata
    submittal_views: List[SubmittalMetadataItem] = []
    
    # Check if a specific metadata file was passed via command line (e.g., python src/main.py MW1.2.json)
    if target_file:
        json_path = target_file if os.path.isabs(target_file) else os.path.join(project_root, target_file)
        if os.path.exists(json_path):
            print(f"Loading specific metadata file: {target_file}")
            views_raw = load_json(json_path)
            for view in views_raw:
                submittal_views.append(SubmittalMetadataItem(**view))
        else:
            print(f"Error: Specified file {target_file} not found.")
            return
    else:
        # Scan both the imported per-sheet metadata and legacy root JSON files.
        print("No specific file provided. Scanning metadata files...")
        metadata_root = os.path.join(project_root, "meta_data_json")
        if os.path.isdir(metadata_root):
            for folder, _, files in os.walk(metadata_root):
                for name in sorted(files):
                    if name.endswith(".json"):
                        for view in load_json(os.path.join(folder, name)):
                            submittal_views.append(SubmittalMetadataItem(**view))
        excluded_jsons = ["schedule.json", "package.json"]
        for item in os.listdir(project_root):
            if item.endswith(".json") and item not in excluded_jsons:
                json_path = os.path.join(project_root, item)
                views_raw = load_json(json_path)
                for view in views_raw:
                    submittal_views.append(SubmittalMetadataItem(**view))
                
    print(f"Loaded {len(submittal_views)} views from metadata.")
    
    # ---------------------------------------------------------
    # Stage 2: Arch Preprocessing (Done once)
    # ---------------------------------------------------------
    
    # 1. Convert Schedule (Always convert to catch Excel updates, if Excel exists)
    if os.path.exists(schedule_excel_path):
        os.makedirs(os.path.dirname(schedule_json_path), exist_ok=True)
        convert_schedule_excel_to_json(schedule_excel_path, schedule_json_path)
    else:
        print(f"Skipping schedule conversion: Excel file {schedule_excel_path} not found. Using existing {schedule_json_path}.")
        
    # ---------------------------------------------------------
    # Stage 3, 4, 5: Rule Execution
    # ---------------------------------------------------------
    for view in submittal_views:
        # Resolve absolute path for view image
        view.source_file = os.path.join(project_root, view.source_file)
        
        # Dynamically resolve arch_crop_image and arch_tags_json from arch_ref
        arch_crop_image, arch_tags_json = resolve_arch_paths(project_root, view.arch_ref)

        if view.arch_ref != "NA":
            # 2. Extract Visible Tags from Arch Drawing (Done once per arch view)
            # Only do this if at least one rule requires the v1 flow (which uses these tags)
            needs_arch_tags = any(getattr(r, "validation_flow", "arch_vs_submittal_v1") == "arch_vs_submittal_v1" for r in rules)
            cache_is_current = False
            if arch_tags_json and os.path.exists(arch_tags_json) and os.path.exists(arch_crop_image):
                try:
                    cached = load_json(arch_tags_json)
                    cache_is_current = (cached.get("extraction_method") in ("pdf_text", "ocr")
                                        and cached.get("view_title") is not None
                                        and os.path.getmtime(arch_crop_image) <= os.path.getmtime(arch_tags_json))
                except (OSError, ValueError):
                    pass
            if needs_arch_tags and arch_tags_json and not cache_is_current:
                try:
                    extract_visible_tags(arch_crop_image, arch_tags_json)
                except (OSError, ValueError, RuntimeError) as exc:
                    print(f"Architectural crop unavailable for {view.arch_ref}: {exc}")
                    # Never reuse stale extraction after a failed refresh.
                    if os.path.exists(arch_tags_json):
                        os.remove(arch_tags_json)

        for rule in rules:
            active_rules = []
            if rule.common_rule_group:
                with open(schedule_json_path, 'r') as f:
                    schedule_data = json.load(f)
                    
                target_schedule = []
                schedule_name = rule.scope_identification.schedule_name if rule.scope_identification else "Schedule"
                if schedule_name in schedule_data:
                    target_schedule = schedule_data[schedule_name]
                elif len(schedule_data) > 0:
                    target_schedule = list(schedule_data.values())[0]
                    
                match_field = rule.scope_identification.match_field if rule.scope_identification else "code / tag"
                
                for item in target_schedule:
                    item_lower = {k.lower(): v for k, v in item.items()}
                    tag = item_lower.get("tag") or item_lower.get("code / tag")
                    desc = item_lower.get("description", "")
                    
                    if target_tag:
                        import re
                        raw_tag = str(tag).strip().upper()
                        split_tags = [t.strip() for t in re.split(r'[,/]', raw_tag) if t.strip()]
                        if str(target_tag).strip().upper() not in split_tags:
                            continue
                    if target_desc and str(desc).strip().upper() != str(target_desc).strip().upper():
                        continue
                        
                    item_group = item_lower.get("schedule_category") or item_lower.get("common_rule_group")
                    if item_group and str(item_group).strip().lower() == rule.common_rule_group.lower():
                        active_rules.append(resolve_active_rule(rule, item, match_field))
            else:
                active_rules.append(rule)
                
            for active_rule in active_rules:
                path_parts = os.path.normpath(view.source_file).split(os.sep)
                if "submittal_crop" in path_parts and len(path_parts) >= 3:
                    submittal_id = path_parts[-3]
                else:
                    submittal_id = path_parts[-2] if len(path_parts) >= 2 else "UnknownSubmittal"
                view_sheet_id = os.path.splitext(path_parts[-1])[0]
                
                # Append active_code_tag to output directory to separate different instances of the same rule
                rule_dir_name = active_rule.rule_id
                if active_rule.active_code_tag:
                    rule_dir_name = f"{active_rule.rule_id}_{active_rule.active_code_tag}"
                    
                rule_output_dir = os.path.join(output_dir, submittal_id, view_sheet_id, rule_dir_name)
    
                validation_flow = getattr(active_rule, "validation_flow", "arch_vs_submittal_v1")
    
                if validation_flow == "arch_vs_submittal_v1":
                    if "Architectural Drawing" in active_rule.required_sources:
                        result = execute_arch_rule(
                            view=view,
                            rule=active_rule,
                            arch_tags_path=arch_tags_json,
                            schedule_path=schedule_json_path,
                            target_tag=target_tag,
                            target_desc=target_desc
                        )
                    else:
                        print(f"Skipping {active_rule.rule_id}: Alternative non-arch flow not implemented yet.")
                        continue
    
                    markup_path = ""
                    if result.needs_markup:
                        markup_path = apply_markup(view, result, active_rule, rule_output_dir)
                        
                    arch_view_title = "Unknown View"
                    if os.path.exists(arch_tags_json):
                        with open(arch_tags_json, 'r') as f:
                            arch_tags_data = json.load(f)
                            arch_view_title = arch_tags_data.get("view_title") or "Unknown View"
                            
                    save_result(
                        submittal_id=submittal_id,
                        view_sheet_id=view_sheet_id, 
                        rule=active_rule, 
                        result=result, 
                        markup_path=markup_path, 
                        view_metadata=view,
                        arch_view_title=arch_view_title,
                        output_base_dir=output_dir
                    )

            
    print("\nPipeline execution completed successfully.")

if __name__ == "__main__":
    run_pipeline()