# Qute Docstring Template Guidelines

Use this template as the standard format for documenting classes, functions, and methods across the Qute codebase.

## Template Structure

Every docstring should follow the Google Python Style Guide format, consisting of a short description, an optional extended description, and explicit sections for arguments, return values, and exceptions raised.

```python
"""[Short Description] - A concise, single-line summary of the object's purpose.

[Extended Description] - A detailed explanation of the object's behavior,
relationships, rules, context, and edge cases. (Optional if the short description is sufficient).

Args:
    [arg_name] ([type]): [Description of the argument, its role, and validation rules.]

Returns:
    [type]: [Description of the return value.]

Raises:
    [ExceptionType]: [Description of the conditions under which this error is raised.]
"""
```

---

## Guidelines by Construct

### 1. Functions & Methods

Include `Args:`, `Returns:`, and `Raises:` sections only if applicable (e.g., do not include `Args:` if the function accepts no parameters).

#### Function Example

```python
def check_register_bounds(register: Qint, idx: int) -> bool:
    """Checks if a qubit index is within the valid range of the register.

    Verifies that the index is non-negative and strictly less than the total
    number of qubits allocated to the specified register.

    Args:
        register (Qint): The quantum integer register to check.
        idx (int): The 0-based qubit index.

    Returns:
        bool: True if the index is within bounds, False otherwise.

    Raises:
        TypeError: If register is not a Qint instance or idx is not an integer.
    """
    if not isinstance(register, Qint):
        raise TypeError("register must be a Qint")
    if not isinstance(idx, int):
        raise TypeError("idx must be an integer")
    return 0 <= idx < register.size
```

### 2. Classes

The class docstring should focus on describing the class's role, state, and relationship to other classes. Document the constructor's parameters in the `__init__` method docstring.

#### Class Example

```python
class Qbool(ASTNode, QubitReference):
    """A quantum boolean variable representing a single qubit.

    Acts as both the AST declaration node in a program and a first-class qubit
    reference that can be passed to gates or control blocks.
    """

    def __init__(self, name: Optional[str] = None, init: Union[bool, int] = 0):
        """Initializes a new Qbool (quantum boolean) variable.

        Args:
            name (Optional[str]): The explicit name of the qubit, or None to derive it.
            init (Union[bool, int]): The initial state of the qubit. Defaults to 0.

        Raises:
            ValueError: If the initial value is not one of 0, 1, False, or True.
        """
        ...
```

### 3. Simple Classes / Constants / Aliases

For very simple classes (e.g., exception classes, empty wrappers, simple data holders) where an extended description and `Args/Returns` sections are not applicable, a concise single-line or short docstring is sufficient.

#### Wrapper Example

```python
class Cbool(ClassicalVariable):
    """A classical boolean variable to store single-qubit measurement outcomes.

    Extends ClassicalVariable to represent a single classical bit resulting from the
    measurement of a Qbool.
    """
    pass
```

### 4. Module Headers

Every Python source file should start with a module-level docstring header containing a description, author information, and licensing metadata.

#### Module Header Example

```python
"""Qute Module Title.

Detailed explanation of the module's contents, overall responsibilities, and how
it interacts with the rest of the compiler stack.

Author: Qute Developer Team
License: MIT License
"""
```
