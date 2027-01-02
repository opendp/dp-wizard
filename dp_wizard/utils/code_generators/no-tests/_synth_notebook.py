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
# ### Context
#
# Next, we'll define our Context. This is where we set the privacy budget,
# and the columns that will be part of the synthetic dataset.

# + tags=["tutorial"]
SYNTH_CONTEXT_BLOCK
# -

# + [markdown] tags=["tutorial"]
# CSV_COMMENT_BLOCK
# -

# ## Results
#
# First, we'll release a contingency table, a data structure which can give us
# DP counts for different combinations of column values.
#
# Check `keys` before running the query. An empty list for a column means
# every value in that synthetic column will be null, even at higher epsilon.
# Use only categories known independently of the private data.

SYNTH_QUERY_BLOCK

# If the category lists are complete and you still see many nulls, the
# privacy budget may be too small for the number of combinations. Try
# selecting fewer columns or fewer cutpoints. Account for any additional
# privacy loss before making another release.

# + [markdown] tags=["tutorial"]
# If we try to run more queries at this point, it will error. Once the privacy budget
# is consumed, the library prevents you from running any more queries.
# -

# + [markdown] tags=["postprocessing"]
# ## Postprocessing
# This code produces the other files that are part of the package.
# -

# + tags=["postprocessing"]
SYNTH_REPORTS_BLOCK
# -
