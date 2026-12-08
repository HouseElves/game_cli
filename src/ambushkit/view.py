"""Static board presentation; dynamic player projections belong to later slices."""
from ambushkit.mapdata import Board


def render_board(board: Board) -> str:
    """Render terrain/elevation with staggered odd-q columns and side features."""
    width = max(len(f'{label} {tile.terrain}/{tile.elevation}') for label, tile in board.hexes.items()) + 2
    lines = ['Terrain/elevation; odd columns sit half a hex lower.']
    for row in range(1, board.rows + 1):
        for parity in (0, 1):
            cells = []
            for index, col in enumerate(board.cols):
                label = f'{col}{row}'
                tile = board.hex_at(label)
                cells.append(f'{label} {tile.terrain}/{tile.elevation}'.ljust(width) if index % 2 == parity else ' ' * width)
            lines.append(''.join(cells).rstrip())
    lines.append('Hexsides: ' + ', '.join(f'{key} {value}' for key, value in board.hexsides.items()))
    return '\n'.join(lines)
