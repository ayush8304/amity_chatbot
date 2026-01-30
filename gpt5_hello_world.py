"""
Simple OpenRouter GPT-4o Connection Test
Connects to OpenRouter and replies "Hello World" with time logging
Tries multiple API keys until one works
"""

import time
import logging
from openai import OpenAI

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# OpenRouter configuration
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# List of API keys to try
API_KEYS = ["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"]


def test_gpt41_connection():
    """Test connection to OpenRouter GPT-4o and get a Hello World response"""
    
    # ===== TIMING: Script Start =====
    script_start_time = time.time()
    logger.info("=" * 60)
    logger.info("🚀 [SCRIPT START] OpenRouter GPT-4o Hello World Test")
    logger.info("=" * 60)
    
    # Model configuration - OpenRouter format
    model_name = "openai/gpt-4o"
    
    # Log configuration
    logger.info(f"📋 Configuration:")
    logger.info(f"   Base URL: {OPENROUTER_BASE_URL}")
    logger.info(f"   Model: {model_name}")
    logger.info(f"   Total API keys to try: {len(API_KEYS)}")
    logger.info("-" * 60)
    
    # Try each API key until one works
    for key_index, api_key in enumerate(API_KEYS, 1):
        logger.info(f"🔑 Trying API key {key_index}/{len(API_KEYS)}: {api_key[:10]}...{api_key[-4:]}")
        
        # ===== TIMING: Client Initialization =====
        init_start_time = time.time()
        
        try:
            client = OpenAI(
                base_url=OPENROUTER_BASE_URL,
                api_key=api_key
            )
            init_duration = time.time() - init_start_time
        except Exception as e:
            logger.warning(f"   ❌ Failed to initialize client: {e}")
            continue
        
        # ===== TIMING: API Call =====
        api_start_time = time.time()
        
        try:
            response = client.chat.completions.create(
                extra_headers={
                    "HTTP-Referer": "https://amity-chatbot.com",
                    "X-Title": "Amity Chatbot Test",
                },
                model=model_name,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a helpful assistant. Reply with exactly 'Hello World!' and nothing else."
                    },
                    {
                        "role": "user",
                        "content": "Say hello"
                    }
                ],
                max_tokens=500
            )
            
            api_duration = time.time() - api_start_time
            logger.info(f"   ✅ API call successful! Duration: {api_duration:.3f}s")
            
            # Extract response content
            reply = response.choices[0].message.content
            usage = response.usage            
            logger.info("-" * 60)
            logger.info("📊 RESPONSE DETAILS:")
            logger.info(f"   💬 Reply: {reply}")
            if usage:
                logger.info(f"   📈 Prompt Tokens: {usage.prompt_tokens}")
                logger.info(f"   📈 Completion Tokens: {usage.completion_tokens}")
                logger.info(f"   📈 Total Tokens: {usage.total_tokens}")
            
            logger.info("-" * 60)
            
            # ===== TIMING: Summary =====
            total_duration = time.time() - script_start_time
            logger.info("⏱️  TIMING SUMMARY:")
            logger.info(f"   🔧 Client Init:      {init_duration:.3f}s")
            logger.info(f"   🌐 API Call:         {api_duration:.3f}s")
            logger.info(f"   ═══════════════════════════════")
            logger.info(f"   🏁 TOTAL DURATION:   {total_duration:.3f}s")
            
            logger.info("=" * 60)
            logger.info("🎉 [SCRIPT END] Test completed successfully!")
            logger.info("=" * 60)
            
            # Print the working key
            print("\n" + "=" * 60)
            print("🔑 WORKING API KEY FOUND!")
            print("=" * 60)
            print(f"\n{api_key}\n")
            print("=" * 60)
            
            return reply, api_key
            
        except Exception as e:
            api_duration = time.time() - api_start_time
            logger.warning(f"   ❌ API call failed ({api_duration:.3f}s): {str(e)[:100]}")
            continue
    
    # No working key found
    logger.error("❌ All API keys failed!")
    return None, None


if __name__ == "__main__":
    result, working_key = test_gpt41_connection()
    if result:
        print(f"\n✅ SUCCESS! GPT-4.1 replied: {result}")
    else:
        print("\n❌ FAILED! None of the API keys worked. Check the logs above for errors.")
