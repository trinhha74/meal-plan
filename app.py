import streamlit as st
from google import genai
from google.genai import types
from pydantic import BaseModel


class GroceryItem(BaseModel):
    category: str
    item: str
    amount: str


class DayPlan(BaseModel):
    day: str
    dinner: str
    is_leftover: bool
    timeline: str
    portions: str


class WeeklyPlan(BaseModel):
    sunday_prep: list[str]
    schedule: list[DayPlan]
    grocery_list: list[GroceryItem]


st.set_page_config(page_title="Family Meal Planner", layout="centered")
st.title("Weekly Meal & Grocery Planner")

try:
    gemini_api_key = st.secrets["GEMINI_API_KEY"]
except KeyError:
    st.error("Missing GEMINI_API_KEY. Add it to `.streamlit/secrets.toml` or Streamlit Cloud secrets.")
    st.stop()

client = genai.Client(api_key=gemini_api_key)

with st.sidebar:
    st.header("Family Profile")
    household = st.text_area(
        "Who, goals & health flags",
        value=(
            "Husband: 39y, 95kg, 1.83m, gym 4x/wk, high cholesterol.\n"
            "Me: 34y, 52kg, 1.56m, gym 5x/wk.\n"
            "Son: 4y, mild seasoning, soft textures."
        ),
    )
    equipment = st.multiselect(
        "Equipment",
        ["Rice Cooker", "Instant Pot", "Oven", "Air Fryer", "Stovetop"],
        default=["Rice Cooker", "Instant Pot"],
    )
    cook_nights = st.slider("Cook nights per week", 1, 7, 3)
    time_window = st.text_input("Dinner time window", "16:45 - 17:30")
    preferences = st.text_input(
        "Taste & rules",
        "Asian flavors, no ready seasoning packets, Finnish frozen shortcuts ok",
    )

pantry = st.text_input(
    "What's already in your fridge/pantry this Sunday?",
    value="carrot, apple, banana, oat, normal soy sauce, oil",
)

if st.button("Generate Weekly Plan", type="primary"):
    prompt = f"""
Create a balanced weekly dinner plan with a few fast breakfasts.

Household:
{household}

Equipment: {', '.join(equipment) or 'None selected'}
Cook nights: {cook_nights}/week (the remaining nights should use leftovers)
Time constraint: {time_window}
Taste and rules: {preferences}
Already available; use these ingredients when possible and do not add them to
shopping unless a meaningful extra amount is needed: {pantry}

Requirements:
- Include generous raw protein amounts suitable for the family's needs.
- Account for cholesterol-conscious choices and smaller, family-friendly portions.
- Make recipes practical for a 4:45-5:30 PM dinner window.
- Give a clear cooking timeline for each day.
- Keep seasoning mild for the child unless it can be added separately at the table.
- Do not use ready-made seasoning packets.
- Sunday prep should be short and include batch cooking or make-ahead steps.
- Produce only the requested structured data.
"""

    with st.spinner("Planning your week..."):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=WeeklyPlan,
                    temperature=0.4,
                ),
            )
            st.session_state["plan"] = WeeklyPlan.model_validate_json(response.text)
        except Exception as exc:
            st.error(f"Could not generate the plan: {exc}")

if "plan" in st.session_state:
    plan: WeeklyPlan = st.session_state["plan"]
    tab1, tab2, tab3 = st.tabs(["Grocery List", "Schedule", "Sunday Prep"])

    with tab1:
        for i, grocery_item in enumerate(plan.grocery_list):
            st.checkbox(
                f"**{grocery_item.item}** — {grocery_item.amount} "
                f"*({grocery_item.category})*",
                key=f"g_{i}",
            )

        with st.expander("Copy-paste list"):
            copy_text = "\n".join(
                f"- [ ] {grocery_item.item} ({grocery_item.amount})"
                for grocery_item in plan.grocery_list
            )
            st.code(copy_text)

    with tab2:
        for day_plan in plan.schedule:
            label = " (Leftover)" if day_plan.is_leftover else " (Cook)"
            with st.expander(f"**{day_plan.day}: {day_plan.dinner}**{label}"):
                st.write(f"**Timeline:** {day_plan.timeline}")
                st.write(f"**Portions:** {day_plan.portions}")

    with tab3:
        for step in plan.sunday_prep:
            st.write(f"- {step}")
