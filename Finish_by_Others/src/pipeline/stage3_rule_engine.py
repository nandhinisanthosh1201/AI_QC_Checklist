import os
import json
from typing import List, Dict, Any
from src.models.data_models import (
    RuleDefinition, 
    SubmittalMetadataItem, 
    ViewResult, 
    ValidationResultFlags,
    DetectedEntity,
    BoundingBox
)
from src.utils.pdf_text import extract_words, match_phrase, normalized_bbox

def load_json(filepath: str) -> Any:
    with open(filepath, 'r') as f:
        return json.load(f)

def run_gate_1_view_applicability(view_type: str, allowed_types: List[str]) -> bool:
    """Gate 1: Check if the submittal view type is in the rule's allowed view types."""
    return view_type.lower() in [t.lower() for t in allowed_types]

def run_gate_2_arch_scope(rule: RuleDefinition, arch_tags_path: str, schedule_path: str, target_tag: str = None, target_desc: str = None) -> tuple[bool, List[str], List[str], List[str]]:
    """
    Gate 2: Intersect required tags from schedule with visible tags in the architectural view.
    Returns: (is_applicable, required_tags, matched_tags, matched_descriptions)
    """
    required_tags = []
    required_descriptions = {} # tag -> description

    # If the rule has already been flattened with an active_code_tag, use it directly!
    if getattr(rule, "active_code_tag", None):
        import re
        split_tags = [t.strip() for t in re.split(r'[,/]', str(rule.active_code_tag)) if t.strip()]
        required_tags = split_tags
        if getattr(rule, "active_description", None):
            for t in split_tags:
                required_descriptions[t.upper()] = rule.active_description
    else:
        # Fallback to older lookup behavior for non-flattened rules
        # 1. Extract required tags from Schedule
        schedule_data = load_json(schedule_path)
        
        if rule.scope_identification:
            schedule_name = rule.scope_identification.schedule_name
            match_field = rule.scope_identification.match_field
            keywords = [kw.lower() for kw in rule.scope_identification.search_keywords] if rule.scope_identification.search_keywords else []
            
            # Fallback logic for sheet name mismatch
            target_schedule = []
            if schedule_name in schedule_data:
                target_schedule = schedule_data[schedule_name]
            elif len(schedule_data) > 0:
                first_key = list(schedule_data.keys())[0]
                target_schedule = schedule_data[first_key]
                
            for item in target_schedule:
                # Use case insensitive matching for dictionary keys
                item_lower_keys = {k.lower(): v for k, v in item.items()}
                
                # If target_tag or target_desc is specified (UI / targeted execution), filter down!
                extracted_tag = item_lower_keys.get("tag") or item_lower_keys.get("code / tag")
                extracted_desc = item_lower_keys.get("description", "")
                
                if target_tag and str(extracted_tag).strip().upper() != str(target_tag).strip().upper():
                    continue # Skip items that are not our target tag
                if target_desc and str(extracted_desc).strip().upper() != str(target_desc).strip().upper():
                    continue # Skip items that are not our target description
                    
                field_value = item_lower_keys.get(match_field.lower(), "")
                # Match if we have keywords, or if we have no keywords but we have a target_tag or target_desc
                if (keywords and any(kw in str(field_value).lower() for kw in keywords)) or (not keywords and (target_tag or target_desc)):
                    if extracted_tag:
                        import re
                        split_tags = [t.strip() for t in re.split(r'[,/]', str(extracted_tag)) if t.strip()]
                        required_tags.extend(split_tags)
                        for t in split_tags:
                            required_descriptions[t.upper()] = item_lower_keys.get("description", "")
                        
        if not required_tags:
            # If no such items in schedule, rule might not apply to this project
            return False, required_tags, [], []
        
    # 2. Check the active tag and description against positioned ARCH text.
    # An unreadable crop raises and is handled as REVIEW_REQUIRED by the caller.
    if not arch_tags_path or not os.path.exists(arch_tags_path):
        raise FileNotFoundError(f"Architectural text cache unavailable: {arch_tags_path}")
    arch_tags_data = load_json(arch_tags_path)
    words = arch_tags_data.get("visible_tags", [])
    if not words:
        raise ValueError(f"Architectural crop contains no readable text: {arch_tags_path}")
    positioned = [{"text": w["tag"], "bbox": w.get("bbox", [0, 0, 0, 0])} for w in words]
    matched_tags = [tag for tag in required_tags if match_phrase(positioned, tag)]
    matched_descriptions = [required_descriptions[tag.upper()] for tag in required_tags
                            if tag.upper() in required_descriptions
                            and match_phrase(positioned, required_descriptions[tag.upper()])]
    return bool(matched_tags or matched_descriptions), required_tags, matched_tags, list(dict.fromkeys(matched_descriptions))


def run_gate_3_submittal_validation(rule: RuleDefinition, submittal_image_path: str) -> dict:
    """Find any resolved expected note in the submittal PDF; no LLM call."""
    try:
        words, size, method = extract_words(submittal_image_path)
        expected = rule.submittal_validation.expected_notes if rule.submittal_validation else []
        if not expected:
            raise ValueError(f"No expected notes configured for {rule.rule_id}")
        for phrase in expected:
            box = match_phrase(words, phrase)
            if box:
                return {"note_found": True, "detected_text": phrase,
                        "bbox": normalized_bbox(box, size), "confidence": 100.0,
                        "reasoning": f"Matched expected note using {method}: {phrase}"}
        return {"note_found": False, "detected_text": "", "bbox": [0, 0, 0, 0],
                "confidence": 100.0, "reasoning": f"No expected note found using {method}."}
    except (OSError, ValueError, RuntimeError) as exc:
        return {"note_found": False, "detected_text": "", "bbox": [0, 0, 0, 0],
                "confidence": 0.0, "reasoning": f"Text extraction unavailable: {exc}",
                "extraction_error": True}


def resolve_decision(rule: RuleDefinition, arch_scope_found: bool, submittal_note_found: bool) -> str:
    """Resolve the final status based on the decision logic matrix in the rule."""
    logic = rule.decision_logic
    
    if arch_scope_found and submittal_note_found:
        return logic.arch_found_submittal_found
    elif arch_scope_found and not submittal_note_found:
        return logic.arch_found_submittal_not_found
    elif not arch_scope_found and submittal_note_found:
        return logic.arch_not_found_submittal_found
    else:
        return logic.arch_not_found_submittal_not_found

def execute_arch_rule(view: SubmittalMetadataItem, rule: RuleDefinition, arch_tags_path: str, schedule_path: str, target_tag: str = None, target_desc: str = None) -> ViewResult:
    """
    Executes the 3-Gate Rule Engine for a single submittal view and a single rule,
    assuming 'Architectural Drawing' is in required_sources.
    """
    print(f"Executing Rule {rule.rule_id} for View {view.view_name}...")
    
    # Init Result
    result = ViewResult(
        view_id=view.view_name,
        view_type=view.view_type,
        view_applicable=False,
        arch_scope_applicable=False,
        active_code_tag=getattr(rule, "active_code_tag", None),
        validation_result=ValidationResultFlags(arch_scope_found=False, submittal_note_found=False),
        status="OMITTED"
    )
    
    # Gate 1: View Applicability
    if rule.execution_flow.check_view_applicability:
        if not run_gate_1_view_applicability(view.view_type, rule.view_applicability.allowed_view_types):
            result.reasoning = f"View type '{view.view_type}' not in allowed types: {rule.view_applicability.allowed_view_types}"
            return result
    
    result.view_applicable = True
    
    # If the Architectural Reference is NA, manual review is required
    if view.arch_ref == "NA":
        result.status = "REVIEW_REQUIRED"
        result.reasoning = "Architectural Reference is NA. Manual review required."
        return result
        
    # Gate 2: Arch Scope
    matched_descriptions = []
    is_applicable = False
    if rule.execution_flow.check_arch_scope:
        try:
            is_applicable, required_tags, matched_tags, matched_descriptions = run_gate_2_arch_scope(rule, arch_tags_path, schedule_path, target_tag, target_desc)
        except (OSError, ValueError, RuntimeError) as exc:
            result.status = "REVIEW_REQUIRED"
            result.reasoning = f"Architectural text extraction unavailable: {exc}"
            result.needs_markup = bool(rule.markup and rule.markup.enabled and result.status in rule.markup.statuses)
            return result
        result.required_tags = required_tags
        result.matched_tags = matched_tags
        result.validation_result.arch_scope_found = is_applicable
        
        if not is_applicable:
            can_early_exit = True
            if rule.decision_logic:
                if rule.decision_logic.arch_not_found_submittal_found != "OMITTED" or \
                   rule.decision_logic.arch_not_found_submittal_not_found != "OMITTED":
                    can_early_exit = False
            
            if can_early_exit:
                result.status = "OMITTED"
                result.reasoning = "No matching tags found in Architectural Scope (Early Exit)."
                return result
                
    result.arch_scope_applicable = is_applicable
            
    # Gate 3: Submittal Validation
    if rule.execution_flow.check_submittal:
        evidence = run_gate_3_submittal_validation(rule, view.source_file)
        
        result.validation_result.submittal_note_found = evidence.get("note_found", False)
        result.confidence_score = evidence.get("confidence", 0.0)
        result.reasoning = evidence.get("reasoning", "")

        bbox = evidence.get("bbox", [0, 0, 0, 0])
        if result.validation_result.submittal_note_found or (isinstance(bbox, list) and len(bbox) == 4 and any(bbox)):
            result.detected_entities.append(DetectedEntity(
                entity_name=f"{rule.rule_name} Note" if result.validation_result.submittal_note_found else f"{rule.rule_name} Object",
                detected_text=evidence.get("detected_text", ""),
                coordinates=BoundingBox(left=bbox[0], top=bbox[1], right=bbox[2], bottom=bbox[3])
            ))

        if evidence.get("extraction_error"):
            result.status = "REVIEW_REQUIRED"
            if rule.markup.enabled and result.status in rule.markup.statuses:
                result.needs_markup = True
            return result
            
    # Resolve Decision
    result.status = resolve_decision(
        rule, 
        result.validation_result.arch_scope_found, 
        result.validation_result.submittal_note_found
    )
    
    # Check if Markup is needed
    if rule.markup.enabled and result.status in rule.markup.statuses:
        result.needs_markup = True
        
    return result
