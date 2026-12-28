# {"tagmap":{
#   "Brief Report": [],
#   "Full Tutorial": ["tutorial"],
#   "Include Postprocessing": ["tutorial", "postprocessing"]
# }}

# # TITLE
#
# CUSTOM_NOTE

# + [markdown] tags=["tutorial"]
# Jump ahead:
# - [Analysis](#Analysis)
# - [Results](#Results)
#
# ## Prerequisites
#
# First install and import the required dependencies:
# WINDOWS_COMMENT_BLOCK
# -

# + tags=["tutorial"]
# %pip install DEPENDENCIES
# -

# + tags=["tutorial"]
IMPORTS_BLOCK
# -

# + [markdown] tags=["tutorial"]
# Then define some utility functions to handle dataframes and plot results:
# -

# + tags=["tutorial"]
UTILS_BLOCK
# -

# + [markdown] tags=["tutorial"]
# ## Analysis
#
# Based on the input you provided, for each column we'll create a Polars expression
# that describes how we want to summarize that column.
# -

COLUMNS_BLOCK

# + [markdown] tags=["tutorial"]
# ### Context
#
# Next, we'll define our Context. This is where we set the privacy budget,
# and set the weight for each query under that overall budget.
# -

# + tags=["tutorial"]
STATS_CONTEXT_BLOCK
# -

# + [markdown] tags=["tutorial"]
# CSV_COMMENT_BLOCK
# -

# ## Results

# + [markdown] tags=["tutorial"]
# Finally, we run the queries and plot the results.
# -

STATS_QUERIES_BLOCK

# + [markdown] tags=["tutorial"]
# We've used all the queries allocated to this context. Try starting one
# more. OpenDP checks the budget before we can release another result.
# -

# + tags=["tutorial"]
BUDGET_CHECK_BLOCK
# -

# + [markdown] tags=["postprocessing"]
# ## Postprocessing
# This code produces the other files that are part of the package.
# -

# + tags=["postprocessing"]
STATS_REPORTS_BLOCK
# -
