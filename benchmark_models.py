"""
LLM Model Benchmarking Script
Compares performance of gpt-5-mini vs gpt-4o-mini for the question:
"what is the fees for btech cse?"

This script mimics the chat flow from routers/chat.py and services/services.py
"""
import os
import time
import json
from datetime import datetime
from dotenv import load_dotenv
from openai import AzureOpenAI

# Load environment variables
load_dotenv()

# =============================================================================
# CONFIGURATION
# =============================================================================

# Azure OpenAI Configuration (same as used in the application)
AZURE_ENDPOINT = os.getenv("AZURE_INTENT_ENDPOINT")
AZURE_API_KEY = os.getenv("AZURE_INTENT_API_KEY")
AZURE_API_VERSION = os.getenv("AZURE_INTENT_API_VERSION", "2025-04-01-preview")

# Test query
TEST_QUERY = "what is the fees for btech cse?"

# Number of runs per model for averaging
NUM_RUNS = 3

# Models to benchmark
MODELS = {
    "gpt-5-mini": {
        "name": "GPT-5 Mini",
        "api_type": "responses",  # Uses responses.create API
        "uses_reasoning": True
    },
    "gpt-4o-mini": {
        "name": "GPT-4o Mini",
        "api_type": "chat",  # Uses chat.completions.create API
        "uses_reasoning": False
    }
}

# System prompt (same as UNIBOT_SYSTEM_PROMPT in services.py)
SYSTEM_PROMPT = """You are UniBot, a helpful and professional counsellor for Amity University admissions.

Key behaviors:
1. Keep your responses concise, ideally 2-3 sentences or less.
2. If you have fee information in context, provide the exact amounts.
3. Be warm and professional in tone.
4. If information is not available, politely say you don't have that specific information."""

# Intent classification prompt
INTENT_SYSTEM_PROMPT = """You are an expert intent classifier for a university admissions chatbot.
Classify user intent at L2 level (granular sub-intents).
Always respond with valid JSON."""


# =============================================================================
# BENCHMARK FUNCTIONS
# =============================================================================

def create_client():
    """Create Azure OpenAI client"""
    return AzureOpenAI(
        azure_endpoint=AZURE_ENDPOINT,
        api_key=AZURE_API_KEY,
        api_version=AZURE_API_VERSION
    )


def benchmark_gpt5_mini(client, query: str) -> dict:
    """
    Benchmark GPT-5-mini using responses.create API
    This is the API used for O-series reasoning models
    """
    start_time = time.time()
    
    try:
        response = client.responses.create(
            model="gpt-5-mini",
            input=[
                {
                    "role": "developer",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": query
                }
            ],
            max_output_tokens=100,
            reasoning={"effort": "minimal"}
        )
        
        end_time = time.time()
        duration = end_time - start_time
        
        return {
            "success": True,
            "duration": duration,
            "response": response.output_text.strip() if response.output_text else "",
            "error": None
        }
    except Exception as e:
        end_time = time.time()
        return {
            "success": False,
            "duration": end_time - start_time,
            "response": None,
            "error": str(e)
        }


def benchmark_gpt4o_mini(client, query: str) -> dict:
    """
    Benchmark GPT-4o-mini using chat.completions.create API
    This is the standard Chat Completions API
    """
    start_time = time.time()
    
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": query
                }
            ],
            max_tokens=100,
            temperature=0
        )
        
        end_time = time.time()
        duration = end_time - start_time
        
        return {
            "success": True,
            "duration": duration,
            "response": response.choices[0].message.content.strip() if response.choices else "",
            "error": None
        }
    except Exception as e:
        end_time = time.time()
        return {
            "success": False,
            "duration": end_time - start_time,
            "response": None,
            "error": str(e)
        }


def benchmark_intent_classification(client, model: str, query: str) -> dict:
    """
    Benchmark intent classification for both models
    """
    classification_prompt = f"""Classify this user query into one of the following intents:
- Fee Details - Domestic Program Fee
- Fee Details - International Program Fee
- Admission Details
- Unknown

User Query: "{query}"

Respond in JSON format:
{{"intent": "...", "confidence": 0.0-1.0, "reasoning": "..."}}"""

    start_time = time.time()
    
    try:
        if model == "gpt-5-mini":
            # Use responses.create for GPT-5-mini
            response = client.responses.create(
                model=model,
                input=[
                    {"role": "developer", "content": INTENT_SYSTEM_PROMPT},
                    {"role": "user", "content": classification_prompt}
                ],
                max_output_tokens=200,
                text={"format": {"type": "json_object"}, "verbosity": "low"},
                reasoning={"effort": "minimal"}
            )
            output_text = response.output_text
        else:
            # Use chat.completions.create for GPT-4o-mini
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": INTENT_SYSTEM_PROMPT},
                    {"role": "user", "content": classification_prompt}
                ],
                max_tokens=200,
                temperature=0,
                response_format={"type": "json_object"}
            )
            output_text = response.choices[0].message.content
        
        end_time = time.time()
        duration = end_time - start_time
        
        return {
            "success": True,
            "duration": duration,
            "response": output_text.strip() if output_text else "",
            "error": None
        }
    except Exception as e:
        end_time = time.time()
        return {
            "success": False,
            "duration": end_time - start_time,
            "response": None,
            "error": str(e)
        }


def run_benchmark():
    """Run the complete benchmark suite"""
    print("=" * 80)
    print("LLM MODEL BENCHMARKING")
    print(f"Test Query: \"{TEST_QUERY}\"")
    print(f"Number of runs per model: {NUM_RUNS}")
    print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    
    # Create client
    print("\n🔧 Initializing Azure OpenAI client...")
    client = create_client()
    print("✅ Client initialized\n")
    
    results = {
        "gpt-5-mini": {
            "response_generation": [],
            "intent_classification": []
        },
        "gpt-4o-mini": {
            "response_generation": [],
            "intent_classification": []
        }
    }
    
    # Warm-up run (not counted)
    print("🔥 Warm-up run (not counted)...")
    try:
        benchmark_gpt5_mini(client, "Hello")
    except:
        pass
    try:
        benchmark_gpt4o_mini(client, "Hello")
    except:
        pass
    print("✅ Warm-up complete\n")
    
    # ==========================================================================
    # BENCHMARK: Response Generation
    # ==========================================================================
    print("-" * 80)
    print("📊 BENCHMARK 1: Response Generation")
    print("-" * 80)
    
    # GPT-5-mini Response Generation
    print(f"\n🧪 Testing GPT-5-mini (Response Generation)...")
    for i in range(NUM_RUNS):
        result = benchmark_gpt5_mini(client, TEST_QUERY)
        results["gpt-5-mini"]["response_generation"].append(result)
        status = "✅" if result["success"] else "❌"
        print(f"   Run {i+1}: {result['duration']:.3f}s {status}")
        if not result["success"]:
            print(f"      Error: {result['error']}")
        time.sleep(0.5)  # Small delay between runs
    
    # GPT-4o-mini Response Generation
    print(f"\n🧪 Testing GPT-4o-mini (Response Generation)...")
    for i in range(NUM_RUNS):
        result = benchmark_gpt4o_mini(client, TEST_QUERY)
        results["gpt-4o-mini"]["response_generation"].append(result)
        status = "✅" if result["success"] else "❌"
        print(f"   Run {i+1}: {result['duration']:.3f}s {status}")
        if not result["success"]:
            print(f"      Error: {result['error']}")
        time.sleep(0.5)
    
    # ==========================================================================
    # BENCHMARK: Intent Classification
    # ==========================================================================
    print("\n" + "-" * 80)
    print("📊 BENCHMARK 2: Intent Classification")
    print("-" * 80)
    
    # GPT-5-mini Intent Classification
    print(f"\n🧪 Testing GPT-5-mini (Intent Classification)...")
    for i in range(NUM_RUNS):
        result = benchmark_intent_classification(client, "gpt-5-mini", TEST_QUERY)
        results["gpt-5-mini"]["intent_classification"].append(result)
        status = "✅" if result["success"] else "❌"
        print(f"   Run {i+1}: {result['duration']:.3f}s {status}")
        if not result["success"]:
            print(f"      Error: {result['error']}")
        time.sleep(0.5)
    
    # GPT-4o-mini Intent Classification
    print(f"\n🧪 Testing GPT-4o-mini (Intent Classification)...")
    for i in range(NUM_RUNS):
        result = benchmark_intent_classification(client, "gpt-4o-mini", TEST_QUERY)
        results["gpt-4o-mini"]["intent_classification"].append(result)
        status = "✅" if result["success"] else "❌"
        print(f"   Run {i+1}: {result['duration']:.3f}s {status}")
        if not result["success"]:
            print(f"      Error: {result['error']}")
        time.sleep(0.5)
    
    return results


def calculate_statistics(results: list) -> dict:
    """Calculate min, max, avg statistics for results"""
    successful = [r for r in results if r["success"]]
    if not successful:
        return {"min": None, "max": None, "avg": None, "success_rate": 0}
    
    durations = [r["duration"] for r in successful]
    return {
        "min": min(durations),
        "max": max(durations),
        "avg": sum(durations) / len(durations),
        "success_rate": len(successful) / len(results) * 100
    }


def generate_report(results: dict) -> str:
    """Generate markdown report with benchmark results"""
    
    # Calculate statistics
    stats = {}
    for model in results:
        stats[model] = {
            "response_generation": calculate_statistics(results[model]["response_generation"]),
            "intent_classification": calculate_statistics(results[model]["intent_classification"])
        }
    
    # Get sample responses
    sample_responses = {}
    for model in results:
        successful_resp = [r for r in results[model]["response_generation"] if r["success"]]
        sample_responses[model] = successful_resp[0]["response"] if successful_resp else "N/A"
    
    report = f"""# LLM Model Benchmarking Report

## Test Configuration

| Parameter | Value |
|-----------|-------|
| **Test Query** | "{TEST_QUERY}" |
| **Number of Runs** | {NUM_RUNS} |
| **Timestamp** | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} |
| **Azure API Version** | {AZURE_API_VERSION} |

---

## Response Generation Benchmark

### Summary Table

| Metric | GPT-5-mini | GPT-4o-mini | Difference |
|--------|------------|-------------|------------|
| **Average Time** | {stats['gpt-5-mini']['response_generation']['avg']:.3f}s | {stats['gpt-4o-mini']['response_generation']['avg']:.3f}s | {abs(stats['gpt-5-mini']['response_generation']['avg'] - stats['gpt-4o-mini']['response_generation']['avg']):.3f}s |
| **Min Time** | {stats['gpt-5-mini']['response_generation']['min']:.3f}s | {stats['gpt-4o-mini']['response_generation']['min']:.3f}s | - |
| **Max Time** | {stats['gpt-5-mini']['response_generation']['max']:.3f}s | {stats['gpt-4o-mini']['response_generation']['max']:.3f}s | - |
| **Success Rate** | {stats['gpt-5-mini']['response_generation']['success_rate']:.0f}% | {stats['gpt-4o-mini']['response_generation']['success_rate']:.0f}% | - |

### API Details

| Model | API Used | Reasoning | Max Tokens |
|-------|----------|-----------|------------|
| **GPT-5-mini** | `responses.create` | `minimal` | 100 |
| **GPT-4o-mini** | `chat.completions.create` | N/A | 100 |

---

## Intent Classification Benchmark

### Summary Table

| Metric | GPT-5-mini | GPT-4o-mini | Difference |
|--------|------------|-------------|------------|
| **Average Time** | {stats['gpt-5-mini']['intent_classification']['avg']:.3f}s | {stats['gpt-4o-mini']['intent_classification']['avg']:.3f}s | {abs(stats['gpt-5-mini']['intent_classification']['avg'] - stats['gpt-4o-mini']['intent_classification']['avg']):.3f}s |
| **Min Time** | {stats['gpt-5-mini']['intent_classification']['min']:.3f}s | {stats['gpt-4o-mini']['intent_classification']['min']:.3f}s | - |
| **Max Time** | {stats['gpt-5-mini']['intent_classification']['max']:.3f}s | {stats['gpt-4o-mini']['intent_classification']['max']:.3f}s | - |
| **Success Rate** | {stats['gpt-5-mini']['intent_classification']['success_rate']:.0f}% | {stats['gpt-4o-mini']['intent_classification']['success_rate']:.0f}% | - |

---

## Sample Responses

### GPT-5-mini Response
```
{sample_responses['gpt-5-mini']}
```

### GPT-4o-mini Response
```
{sample_responses['gpt-4o-mini']}
```

---

## Raw Results

### Response Generation - All Runs

| Run | GPT-5-mini | GPT-4o-mini |
|-----|------------|-------------|
"""
    
    # Add raw results for response generation
    for i in range(NUM_RUNS):
        gpt5_dur = results['gpt-5-mini']['response_generation'][i]['duration']
        gpt5_status = "✅" if results['gpt-5-mini']['response_generation'][i]['success'] else "❌"
        gpt4o_dur = results['gpt-4o-mini']['response_generation'][i]['duration']
        gpt4o_status = "✅" if results['gpt-4o-mini']['response_generation'][i]['success'] else "❌"
        report += f"| {i+1} | {gpt5_dur:.3f}s {gpt5_status} | {gpt4o_dur:.3f}s {gpt4o_status} |\n"
    
    report += f"""
### Intent Classification - All Runs

| Run | GPT-5-mini | GPT-4o-mini |
|-----|------------|-------------|
"""
    
    # Add raw results for intent classification
    for i in range(NUM_RUNS):
        gpt5_dur = results['gpt-5-mini']['intent_classification'][i]['duration']
        gpt5_status = "✅" if results['gpt-5-mini']['intent_classification'][i]['success'] else "❌"
        gpt4o_dur = results['gpt-4o-mini']['intent_classification'][i]['duration']
        gpt4o_status = "✅" if results['gpt-4o-mini']['intent_classification'][i]['success'] else "❌"
        report += f"| {i+1} | {gpt5_dur:.3f}s {gpt5_status} | {gpt4o_dur:.3f}s {gpt4o_status} |\n"
    
    # Winner determination
    gpt5_total = stats['gpt-5-mini']['response_generation']['avg'] + stats['gpt-5-mini']['intent_classification']['avg']
    gpt4o_total = stats['gpt-4o-mini']['response_generation']['avg'] + stats['gpt-4o-mini']['intent_classification']['avg']
    
    winner = "GPT-5-mini" if gpt5_total < gpt4o_total else "GPT-4o-mini"
    faster_by = abs(gpt5_total - gpt4o_total)
    percentage = (faster_by / max(gpt5_total, gpt4o_total)) * 100
    
    report += f"""
---

## Conclusion

Based on the benchmark results:

- **Winner (Speed)**: {winner}
- **Combined Average (Response + Intent)**: 
  - GPT-5-mini: {gpt5_total:.3f}s
  - GPT-4o-mini: {gpt4o_total:.3f}s
- **Difference**: {faster_by:.3f}s ({percentage:.1f}% faster)

> [!NOTE]
> These benchmarks measure only latency/speed. Response quality, accuracy, and capabilities may differ between models.
"""
    
    return report


def main():
    """Main entry point"""
    try:
        # Run benchmarks
        results = run_benchmark()
        
        # Generate report
        print("\n" + "=" * 80)
        print("📝 GENERATING REPORT")
        print("=" * 80)
        
        report = generate_report(results)
        
        # Save report to file
        report_path = os.path.join(os.path.dirname(__file__), "benchmark_report.md")
        with open(report_path, "w") as f:
            f.write(report)
        
        print(f"\n✅ Report saved to: {report_path}")
        
        # Also print the report
        print("\n" + "=" * 80)
        print("BENCHMARK REPORT")
        print("=" * 80)
        print(report)
        
    except Exception as e:
        print(f"\n❌ Benchmark failed: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
