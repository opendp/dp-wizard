import csv
import re
from pathlib import Path

from yaml import dump


# https://stackoverflow.com/a/6027615/10727889
def flatten_dict(dictionary, parent_key=None):
    """
    Walk tree to return flat dictionary.
    >>> from pprint import pp
    >>> pp(flatten_dict({
    ...     "inputs": {
    ...         "data": "fake.csv"
    ...     },
    ...     "outputs": {
    ...         "a column": {
    ...             "(0, 1]": 24,
    ...             "(1, 2]": 42,
    ...         }
    ...     }
    ... }))
    {'inputs: data': 'fake.csv',
     'outputs: a column: (0, 1]': 24,
     'outputs: a column: (1, 2]': 42}
    """
    separator = ": "
    items = []
    for key, value in dictionary.items():
        if parent_key is None:
            # A column name can contain ": mean: " just like a group label.
            # Escape ": " as ":\ " and ":\ " as ":\\ " to keep them distinct.
            new_key = re.sub(r":(?=\\* )", r":\\", key)
        else:
            new_key = parent_key + separator + key
        if isinstance(value, dict):
            items.extend(flatten_dict(value, new_key).items())
        else:
            items.append((new_key, value))
    return dict(items)


flat_report = flatten_dict(OUTPUTS)
with Path(CSV_REPORT_PATH).open(mode="w", newline="") as handle:
    writer = csv.writer(handle)
    for kv_pair in flat_report.items():
        writer.writerow(kv_pair)
