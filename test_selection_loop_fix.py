"""
Test script to verify the complete program selection flow:
1. User asks "BBA Options" → CLARIFYING_QUESTION (lists programs)
2. User says "BBA Business Development" → CLARIFYING_QUESTION (asks fees/eligibility)
3. User says "fees" → FEE_DETAILS_DOMESTIC_PROGRAM_FEE
"""

import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from services.conversation_context import ConversationContextService
from services.intent_classifier import IntentClassifier, IntentType

def test_complete_flow():
    """Test the complete program selection flow"""
    
    print("=" * 80)
    print("TESTING COMPLETE PROGRAM SELECTION FLOW")
    print("=" * 80)
    
    context_service = ConversationContextService()
    intent_classifier = IntentClassifier(
        azure_endpoint=os.getenv("AZURE_INTENT_ENDPOINT"),
        azure_api_key=os.getenv("AZURE_INTENT_API_KEY"),
        model_deployment=os.getenv("AZURE_INTENT_MODEL_DEPLOYMENT"),
        api_version=os.getenv("AZURE_INTENT_API_VERSION")
    )
    
    # =========================================================================
    # STEP 2: User selects "BBA Business Development" after seeing list
    # =========================================================================
    print("\n" + "=" * 80)
    print("STEP 2: User selects 'BBA Business Development'")
    print("=" * 80)
    
    context_step2 = [
        {"role": "user", "content": "BBA Options"},
        {"role": "assistant", "content": """We have multiple programs matching your query, such as BBA, BBA (Artificial Intelligence), BBA (Business Development), BBA (Business Development) (Honours/Honours with Research), etc.. Which ONE would you like to know about first?"""}
    ]
    
    user_selection = "BBA Business Development"
    rewritten_step2, was_rewritten = context_service.rewrite_query_with_context(user_selection, context_step2)
    
    print(f"\nOriginal: '{user_selection}'")
    print(f"Rewritten: '{rewritten_step2}'")
    
    result_step2 = intent_classifier.classify_intent(rewritten_step2)
    print(f"\nIntent: {result_step2.intent.value}")
    print(f"Confidence: {result_step2.confidence}")
    
    step2_pass = result_step2.intent == IntentType.CLARIFYING_QUESTION
    print(f"\n{'✅ PASS' if step2_pass else '❌ FAIL'}: Expected CLARIFYING_QUESTION (to ask fees/eligibility)")
    
    # =========================================================================
    # STEP 3: User says "fees" after being asked fees/eligibility
    # =========================================================================
    print("\n" + "=" * 80)
    print("STEP 3: User says 'fees'")
    print("=" * 80)
    
    context_step3 = [
        {"role": "user", "content": "BBA Options"},
        {"role": "assistant", "content": """We have multiple programs matching your query, such as BBA, BBA (Artificial Intelligence), BBA (Business Development), etc.. Which ONE would you like to know about first?"""},
        {"role": "user", "content": "BBA Business Development"},
        {"role": "assistant", "content": """I see you're interested in BBA (Business Development). Would you like to know about the fees or the eligibility criteria?"""}
    ]
    
    user_fees = "fees"
    rewritten_step3, was_rewritten = context_service.rewrite_query_with_context(user_fees, context_step3)
    
    print(f"\nOriginal: '{user_fees}'")
    print(f"Rewritten: '{rewritten_step3}'")
    
    result_step3 = intent_classifier.classify_intent(rewritten_step3)
    print(f"\nIntent: {result_step3.intent.value}")
    print(f"Confidence: {result_step3.confidence}")
    
    step3_pass = result_step3.intent == IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE
    print(f"\n{'✅ PASS' if step3_pass else '❌ FAIL'}: Expected FEE_DETAILS_DOMESTIC_PROGRAM_FEE")
    
    # =========================================================================
    # FINAL RESULTS
    # =========================================================================
    print("\n" + "=" * 80)
    print("FINAL RESULTS")
    print("=" * 80)
    print(f"Step 2 (Program Selection → CLARIFYING_QUESTION): {'✅ PASS' if step2_pass else '❌ FAIL'}")
    print(f"Step 3 (User says 'fees' → FEE_DETAILS_DOMESTIC_PROGRAM_FEE): {'✅ PASS' if step3_pass else '❌ FAIL'}")
    print("=" * 80)
    
    return step2_pass and step3_pass


if __name__ == "__main__":
    test_complete_flow()
