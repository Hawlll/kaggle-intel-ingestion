# OUTPUTS

output "raw_notebooks_bucket" {
  description = "Bucket name for raw Kaggle notebooks"
  value       = aws_s3_bucket.raw_notebooks.id
}

output "processed_insights_bucket" {
  description = "Bucket name for Bedrock-generated JSON insights"
  value       = aws_s3_bucket.processed_insights.id
}

output "ingestor_lambda_name" {
  description = "Name of the Ingestor Lambda (to trigger manually if needed)"
  value       = aws_lambda_function.ingestor.function_name
}

output "dynamodb_table_name" {
  description = "The DynamoDB table storing indexed strategies"
  value       = aws_dynamodb_table.kaggle_insights.name
}
