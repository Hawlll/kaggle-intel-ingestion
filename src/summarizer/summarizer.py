import boto3
import json
import os
from decimal import Decimal
from datetime import datetime
from boto3.dynamodb.conditions import Attr

dynamodb = boto3.resource('dynamodb')
bedrock = boto3.client('bedrock-runtime')

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal): return float(obj)
        return super(DecimalEncoder, self).default(obj)

def handler(event, context):
    # Dynamically target the current Playground Series competition
    comp_id = event.get('competition_id')
    
    table = dynamodb.Table("KaggleInsights")
    global_table = dynamodb.Table("CompetitionGlobalInsights")
    
    response = table.scan(
        FilterExpression=Attr('competition_id').eq(comp_id)
    )
    items = response['Items']

    if not items:
        return {"status": "skipped", "reason": f"No notebooks met threshold for {comp_id}"}

    # Meta-Analysis Prompt
    meta_prompt = f"""
    You are an expert Kaggle Grandmaster. Analyze these top-tier notebook summaries for {comp_id}.
    The metric is {event.get('metric_name')}.
    
    1. Consensus: What preprocessing or model choices are the 'baseline' for the top 10%?
    2. Breakthroughs: What unique feature engineering 'magic' gave users the edge?
    3. Traps: What common approaches resulted in lower scores or high variance?
    
    Data: {json.dumps(items, cls=DecimalEncoder)}
    """

    payload = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": [{"type": "text", "text": meta_prompt}]}]
    }
    
    res = bedrock.invoke_model(modelId='us.anthropic.claude-sonnet-4-6', body=json.dumps(payload))
    summary = json.loads(res['body'].read())['content'][0]['text']

    global_table.put_item(Item={
        'competition_id': comp_id,
        'last_updated': datetime.now().strftime("%Y-%m-%d"),
        'meta_insight': summary
    })

    return {"status": "success", "count": len(items)}
