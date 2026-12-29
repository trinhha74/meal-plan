import streamlit as st
from google import genai
from google.genai import types
from pydantic import BaseModel


class GroceryItem(BaseModel):
    category: str
    item: str
    amount: str


class HouseholdPortion(BaseModel):
    person: str
    cooked_portion_g: int
    estimated_calories: int
    estimated_protein_g: int


class DayPlan(BaseModel):
    day: str
    dinner: str
    is_leftover: bool
    timeline: str
    portions: str
    household_portions: list[HouseholdPortion]


class WeeklyPlan(BaseModel):
    sunday_prep: list[str]
    schedule: list[DayPlan]
    grocery_list: list[GroceryItem]


st.set_page_config(
    page_title="Family Meal Planner",
    page_icon="🍲",
    layout="centered",
    ## initial_sidebar_state="collapsed",
)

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
            "Me: 34y, 52kg, 1.56m, gym 2x/wk.\n"
            "Son: 4y, mild seasoning, soft textures."
        ),
    )
    equipment = st.multiselect(
        "Equipment",
        ["Rice Cooker", "Instant Pot", "Oven", "Air Fryer", "Stovetop", "Blender"],
        default=["Rice Cooker", "Instant Pot", "Oven", "Stovetop"],
    )
    cook_nights = st.slider("Cook nights per week", 1, 7, 3)
    time_window = st.text_input("Dinner time window", "16:45 - 17:30")
    preferences = st.text_area(
        "Prefered Taste & Rules",
        "Asian flavors,\n"
        "no ready seasoning packets,\n"
        "Finnish frozen vegetable shortcuts ok",
    )

    st.subheader("Portion & Protein Floors")
    min_raw_chicken_for_2_dinners_g = st.number_input(
        "Min raw chicken for 2 dinners (g)",
        min_value=300,
        max_value=2500,
        value=850,
        step=50,
    )
## -- this is a rough estimate protein content based on chicken breast. Adjust as necessary for your family's preferences and dietary requirements.
    chicken_protein_density = st.number_input(
        "Assumed protein per g raw chicken",
        min_value=0.15,
        max_value=0.30,
        value=0.21,
        step=0.01,
    )

    st.divider()
    with st.expander("Recent Meals (Cooldown)"):
        recent_meals = st.session_state.get("recent_meals", [])
        if recent_meals:
            for meal in reversed(recent_meals[-9:]):
                st.caption(f"• {meal}")
        else:
            st.caption("No meals logged yet.")

        if st.button("Clear History", use_container_width=True):
            st.session_state["recent_meals"] = []
            st.rerun()

pantry = st.text_input(
    "What's already in your fridge/pantry this Sunday?",
    value="carrot, apple, banana, oat, normal soy sauce, oil",
)

cravings = st.text_input(
    "Things I crave",
    placeholder="e.g., salmon, spicy noodles, crispy potatoes",
)


if st.button("Generate Weekly Plan", type="primary"):
    
    min_2_dinner_protein_g = round(min_raw_chicken_for_2_dinners_g * chicken_protein_density)

    # [SPOT 1] Read cooldown list before building the prompt
    recent_meals: list[str] = st.session_state.get("recent_meals", [])
    cooldown_meals = recent_meals[-9:]  # last ~3 weeks of 3-cook-night plans
    cooldown_text = ", ".join(cooldown_meals) if cooldown_meals else "None yet"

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
Things I crave; incorporate these into the menu when practical: {cravings or "None specified"}
Cooldown meals (do not repeat these): {cooldown_text}

Requirements:
- Include generous raw protein amounts suitable for the family's needs.
- Account for cholesterol-conscious choices and smaller, family-friendly portions.
- Make recipes practical for a 45 minutes dinner cooking window.
- Give a clear cooking timeline for each day.
- For each dinner, estimate a cooked plated portion in grams, calories, and protein separately for each person in family profile using their household profiles.
- The serving for each person relative to their profile (eg. weight, gender, age) ; include rice and sides in each cooked portion weight.
- Return one household_portions entry per person with person, cooked_portion_g, estimated_calories, and estimated_protein_g as whole numbers.
- Estimate nutrition for the actual suggested serving, including sauces and cooking fats; label all values as estimates, not medical targets.
- For leftover days, repeat the corresponding cooked dinner's serving weights and nutrition estimates.
- Keep seasoning mild for the child unless it can be added separately at the table.
- Do not use ready-made seasoning packets. Finnish frozen shortcuts with minimal additives are allowed.
- Sunday prep should be short and include batch cooking or make-ahead steps.
- Produce only the requested structured data.

Hard portion & protein floors:
    - Baseline raw chicken for 2 dinners: {min_raw_chicken_for_2_dinners_g} g
    - Equivalent 2-dinner protein floor for non-chicken meals (salmon, extra-lean beef/turkey, tofu+edamame): ~{min_2_dinner_protein_g} g total protein
    - Translate to realistic raw weights per protein source (do NOT just copy the chicken gram number blindly)
    - Respect high_cholesterol: favor salmon, extra-lean cuts, or tofu/edamame combos over fatty beef cuts or heavy cream/coconut sauces
    - Set protein_source_type and estimated_raw_grams on each DayPlan

"""

    with st.spinner("Planning your week..."):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=WeeklyPlan,
                    temperature=0.5,
                ),
            )
            plan = WeeklyPlan.model_validate_json(response.text)
            st.session_state["plan"] = plan

            existing = st.session_state.get("recent_meals", [])
            new_titles = [
                day_plan.dinner
                for day_plan in plan.schedule
                if not day_plan.is_leftover
            ]
            # Deduplicate while preserving order, keep last 18 entries
            merged = list(dict.fromkeys(existing + new_titles))
            st.session_state["recent_meals"] = merged[-18:]
            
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
                if hasattr(day_plan, "household_portions"):
                    st.caption("Approximate estimates for suggested cooked plate sizes, including sides:")
                    for serving in day_plan.household_portions:
                        st.write(
                            f"**{serving.person}:** ~{serving.cooked_portion_g} g, "
                            f"~{serving.estimated_calories} kcal, "
                            f"~{serving.estimated_protein_g} g protein"
                        )
                else:
                    st.caption("Generate a new plan to see individual serving estimates.")

    with tab3:
        for step in plan.sunday_prep:
            st.write(f"- {step}")
