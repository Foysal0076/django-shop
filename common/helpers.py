def format_price(price):
    """
    Format a price value to a string with two decimal places and a currency symbol.

    Args:
        price (float): The price value to format.

    Returns:
        str: The formatted price string.
    """
    return f'${price:.2f}'
