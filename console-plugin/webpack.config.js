const path = require("path");
const { ConsoleRemotePlugin } = require("@openshift-console/dynamic-plugin-sdk-webpack");
const extensions = require("./console-extensions.json");

/** @type {import('webpack').Configuration} */
module.exports = {
  entry: path.resolve(__dirname, "src", "index.ts"),
  target: "web",
  output: {
    filename: "plugin.js",
    path: path.resolve(__dirname, "dist"),
    library: {
      name: "hfVllmConsolePlugin",
      type: "var",
    },
  },
  resolve: {
    extensions: [".ts", ".tsx", ".js", ".json"],
  },
  module: {
    rules: [
      {
        test: /\.tsx?$/,
        exclude: /node_modules/,
        use: {
          loader: "ts-loader",
          options: {
            transpileOnly: true,
          },
        },
      },
      {
        test: /\.css$/,
        use: ["style-loader", "css-loader"],
      },
    ],
  },
  plugins: [
    new ConsoleRemotePlugin({
      extensions,
      sharedModules: {
        react: {
          singleton: true,
          requiredVersion: "^17.0.1",
        },
        "react-dom": {
          singleton: true,
          requiredVersion: "^17.0.1",
        },
      },
    }),
  ],
  devServer: {
    static: {
      directory: path.join(__dirname, "dist"),
    },
    hot: true,
    port: 9001,
    historyApiFallback: true,
  },
};
