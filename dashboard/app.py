import streamlit as st
import boto3
import pandas as pd
from decimal import Decimal

# Initialize AWS
dynamodb = boto3.resource('dynamodb', region_name='us-east-1')
global_table = dynamodb.Table('CompetitionGlobalInsights')
insights_table = dynamodb.Table('KaggleInsights')

st.set_page_config(page_title="Kaggle Intelligence Hub", layout="wide")

# Helper to convert Decimal to float for Pandas/Streamlit
def decode_decimal(obj):
    if isinstance(obj, list):
        return [decode_decimal(i) for i in obj]
    elif isinstance(obj, dict):
        return {k: decode_decimal(v) for k, v in obj.items()}
    elif isinstance(obj, Decimal):
        return float(obj)
    return obj

# 1. Sidebar - Competition Selector
st.sidebar.title("Navigation")
comp_id = st.sidebar.text_input("Competition ID", value="s5e11-loan-default")

# 2. Fetch Data
def get_data(id):
    summary = global_table.get_item(Key={'competition_id': id}).get('Item')
    details = insights_table.scan(
        FilterExpression=boto3.dynamodb.conditions.Attr('competition_id').eq(id)
    ).get('Items', [])
    return decode_decimal(summary), decode_decimal(details)

summary_data, notebook_data = get_data(comp_id)

# 3. UI Layout
st.title("📊 Kaggle Intelligence Hub")
st.markdown(f"### Analysis for: `{comp_id}`")

tabs = st.tabs(["🌐 Global Strategy", "🔬 Individual Notebooks"])

with tabs[0]:
    if summary_data:
        col1, col2 = st.columns([2, 1])
        with col1:
            st.header("Meta-Analysis Summary")
            st.markdown(summary_data.get('meta_insight', "No summary found."))
        with col2:
            st.metric("Metric", summary_data.get('metric', 'N/A'))
            st.caption(f"Last Updated: {summary_data.get('last_updated')}")
    else:
        st.warning("No global summary found for this competition.")

with tabs[1]:
    if notebook_data:
        # Convert to DataFrame for a clean table view
        df = pd.DataFrame(notebook_data)
        
        # Flatten the nested 'analysis' for the table display
        df['model'] = df['analysis'].apply(lambda x: x.get('model_type', {}).get('primary', 'N/A'))
        
        # Display the main table
        st.subheader("Top Performing Notebooks")
        st.dataframe(
            df[['notebook_id', 'primary_score', 'model']],
            use_container_width=True,
            hide_index=True
        )

        # Drill-down selector
        st.divider()
        st.subheader("Deep Dive: Magic Formulas")
        selected_id = st.selectbox("Select a Notebook to view individual 'Magic Formula'", df['notebook_id'])
        
        specific_nb = next(item for item in notebook_data if item["notebook_id"] == selected_id)
        
        c1, c2 = st.columns(2)
        with c1:
            st.info("**Magic Formula**")
            st.write(specific_nb['analysis'].get('magic_formula'))
        with c2:
            st.success("**Feature Engineering**")
            st.json(specific_nb['analysis'].get('feature_engineering_tricks'))
    else:
        st.info("No individual notebook analyses found.")
