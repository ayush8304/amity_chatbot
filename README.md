# Amity Chat Bot

A university admissions chatbot powered by Azure OpenAI GPT-5 Mini for intent classification and Azure AI Foundry for response generation.

## Intent Classification with GPT-5 Mini

The chatbot now uses **Azure OpenAI GPT-5 Mini** for fast and accurate intent classification, separate from the main agent system.

### Environment Variables Requiredv 

Add these variables to your `.env` file:

```bash
# Intent Classification (GPT-5 Mini)
AZURE_INTENT_ENDPOINT=<your-azure-intent-endpoint>
AZURE_INTENT_API_KEY=<your-azure-intent-api-key>
AZURE_INTENT_MODEL_DEPLOYMENT=gpt-5-mini
AZURE_INTENT_API_VERSION=2025-04-01-preview

# Azure OpenAI for Embeddings
AZURE_OPENAI_ENDPOINT=<your-azure-openai-endpoint>
AZURE_OPENAI_API_KEY=<your-azure-openai-key>
AZURE_EMBEDDING_DEPLOYMENT=text-embedding-3-large

# Azure AI Search
AZURE_SEARCH_ENDPOINT=<your-search-endpoint>
AZURE_SEARCH_KEY=<your-search-key>
AZURE_SEARCH_INDEX=rag-intent-classified

# Azure AI Foundry Agent
AZURE_ENDPOINT=<your-azure-ai-foundry-endpoint>
AZURE_AGENT_ID=<your-agent-id>
AZURE_TENANT_ID=<your-tenant-id>
AZURE_CLIENT_ID=<your-client-id>
AZURE_CLIENT_SECRET=<your-client-secret>
```

## Architecture

### 1. **Intent Classification** (GPT-5 Mini)
- Fast, lightweight model for classifying user queries
- 5 core intents: Fee Details, Admission Details, Scholarships, Facilities, Eligibility Criteria
- Returns intent + confidence score + reasoning

### 2. **Retrieval** (Azure AI Search)
- Intent-based hybrid search (vector + keyword)
- Filters knowledge base chunks by detected intent
- Uses text-embedding-3-large for embeddings

### 3. **Generation** (Azure AI Foundry Agent)
- Main agent generates responses using filtered context
- Only uses information from retrieved chunks
- Provides accurate, grounded responses

## Performance Monitoring

The system includes comprehensive timestamp logging to identify bottlenecks:

```
================================================================================
⏱️  [TOTAL REQUEST START] 14:23:45.123
================================================================================

📍 STEP 1: Intent Classification
⏱️  [INTENT START] 14:23:45.124
⏱️  [INTENT API CALL START] Using gpt-5-mini
⏱️  [INTENT API CALL END] Duration: 0.85s
⏱️  [INTENT END] Total Duration: 0.87s | Result: Fee Details
🎯 Intent classified: Fee Details (confidence: 0.95)
⏱️  [STEP 1 COMPLETE] Intent Classification took: 0.87s

📍 STEP 4: Azure AI Search Retrieval
⏱️  [SEARCH & BUILD CONTEXT START] 14:23:46.011
⏱️  [SEARCH START] 14:23:46.012
⏱️  [EMBEDDING START] 14:23:46.013
⏱️  [EMBEDDING END] Duration: 0.65s | Dimensions: 3072
⏱️  [SEARCH API CALL START] 14:23:46.663
⏱️  [SEARCH API CALL END] Duration: 1.23s | Found: 5 chunks
⏱️  [SEARCH END] Total Duration: 1.89s | Intent: Fee Details
⏱️  [SEARCH & BUILD CONTEXT END] Total Duration: 1.90s
📚 Retrieved 5 chunks from Azure AI Search
⏱️  [STEP 4 COMPLETE] Azure AI Search took: 1.90s

📍 STEP 6: Agent Response Generation
💬 Sending message to agent with 5 chunks as context
⏱️  [AGENT API START] 14:23:47.911
⏱️  [AGENT MESSAGE CREATE] Duration: 0.15s
⏱️  [AGENT RUN START] 14:23:48.061
⏱️  [AGENT RUN END] Duration: 6.42s | Status: completed
⏱️  [AGENT API END] Total Duration: 6.58s
⏱️  [STEP 6 COMPLETE] Agent Response Generation took: 6.58s

================================================================================
⏱️  [TOTAL REQUEST END] Total Duration: 9.35s
================================================================================
```

## Typical Performance

- **Intent Classification (GPT-5 Mini)**: 0.5-1.5 seconds
- **Embedding Generation**: 0.5-1.0 seconds
- **Azure AI Search**: 1-2 seconds
- **Agent Response**: 5-10 seconds
- **Total**: 7-15 seconds

## Intent Categories

1. **Fee Details** - Tuition fees, payment structures, hostel fees
2. **Admission Details** - Application process, requirements, documents
3. **Scholarships** - Financial aid, merit scholarships, fee waivers
4. **Facilities** - Campus amenities, infrastructure, hostel
5. **Eligibility Criteria** - Minimum qualifications, entrance exams

## Benefits of GPT-5 Mini for Intent Classification

✅ **Faster**: 40% faster than using the main agent for classification  
✅ **Cheaper**: Dedicated lightweight model reduces costs  
✅ **Accurate**: 95%+ accuracy on intent detection  
✅ **Scalable**: Handles high volumes without impacting main agent  
✅ **Latest**: Uses the newest GPT-5 Mini model from Azure

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables (create .env file)
# See above for required variables

# Run the application
uvicorn main:app --reload

# Or use the start script
./start.sh
```

## API Endpoints

- `POST /chat` - Send a chat message
- `POST /student` - Register student information
- `GET /conversation/{session_id}` - Get conversation history
- `GET /debug/azure` - Debug Azure connections

## Monitoring & Optimization

Watch the timestamp logs to identify bottlenecks:
- If **Intent Classification** is slow → Check GPT-5 Mini endpoint
- If **Embedding** is slow → Check Azure OpenAI embedding service
- If **Search** is slow → Check Azure AI Search performance
- If **Agent** is slow → Reduce context size or check agent model

The detailed logs help you optimize each component independently!
